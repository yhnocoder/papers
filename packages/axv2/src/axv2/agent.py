import os
import signal
import subprocess
import sys
from contextlib import ExitStack, contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from threading import Event
from typing import Self

from prefect import get_run_logger
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import GlobalConcurrencyLimitCreate
from prefect.concurrency.sync import concurrency
from prefect.exceptions import ObjectAlreadyExists, ObjectNotFound
from prefect.runtime import flow_run
from prefect.variables import Variable
from pydantic import BaseModel, ConfigDict, field_validator

STOPPED = "axv2_claude_blocked"
LIMIT_MESSAGE = f"Claude limit reached. After reset, run prefect variable unset {STOPPED} before retry."
LAUNCH = "axv2-claude-launch"
CANCEL = ContextVar[Event]("cancel")


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: dict[str, str]

    @field_validator("files")
    @classmethod
    def check_files(cls, files: dict[str, str]) -> dict[str, str]:
        if "SKILL.md" not in files:
            raise ValueError("Missing SKILL.md")
        for name in files:
            if name == "." or Path(name).is_absolute() or ".." in Path(name).parts or str(Path(name)) != name:
                raise ValueError(f"Invalid Skill path: {name}")
        return dict(sorted(files.items()))

    @classmethod
    def load(cls, folder: str | Path) -> Self:
        root = Path(folder)
        return cls(
            files={
                p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
                for p in root.rglob("*")
                if "__pycache__" not in p.parts and not p.name.startswith(".") and not p.is_dir()
            }
        )

    def write(self, folder: Path) -> None:
        for name, content in self.files.items():
            path = folder / "skill" / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")


def ensure_limit(name: str, default: int) -> None:
    with get_client(sync_client=True) as client:
        try:
            client.read_global_concurrency_limit_by_name(name)
        except ObjectNotFound:
            with suppress(ObjectAlreadyExists):
                client.create_global_concurrency_limit(GlobalConcurrencyLimitCreate(name=name, limit=default))


def terminate(child: subprocess.Popen) -> None:
    if child.poll() is not None:
        return
    with suppress(ProcessLookupError):
        os.killpg(child.pid, signal.SIGTERM)
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        with suppress(ProcessLookupError):
            os.killpg(child.pid, signal.SIGKILL)
        child.wait()


def run_agent(
    folder: Path, skill: Skill, model: str, timeout: int, *, allow_subagents: bool = False, on_tick=None
) -> None:
    if os.getenv("AXV2_OFFLINE") == "1":
        raise RuntimeError("Cannot launch agentrun in offline mode")
    skill.write(folder)
    command = [
        "agentrun",
        "claude-code",
        "--cwd",
        str(folder),
        "--model",
        model,
        "--timeout",
        str(timeout),
        *([] if allow_subagents else ["--no-subagents"]),
        "--path",
        str(Path(sys.executable).parent),
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1",
        "--format",
        "jsonl",
        "--prompt",
        "读 skill/SKILL.md，按它做。只在当前目录读写。",
    ]
    cancelled = CANCEL.get(Event())
    if cancelled.is_set():
        raise InterruptedError("Flow interrupted")
    with concurrency(f"axv2-{model}", strict=True), ExitStack() as stack:
        with concurrency(LAUNCH, strict=True):
            if cancelled.is_set():
                raise InterruptedError("Flow interrupted")
            if Variable.get(STOPPED):
                raise RuntimeError(LIMIT_MESSAGE)
            try:
                child = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    start_new_session=True,
                )
            except OSError:
                cancelled.set()
                raise
            stack.callback(terminate, child)
        while True:
            try:
                out, errors = child.communicate(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if on_tick:
                    on_tick()
                if cancelled.is_set():
                    raise InterruptedError("Flow interrupted") from None
        if child.returncode == 4:
            with concurrency(LAUNCH, strict=True):
                Variable.set(STOPPED, True, overwrite=True)
            raise RuntimeError(LIMIT_MESSAGE)
        if child.returncode:
            if child.returncode == 2 or "[claude-code:unrecognized_model]" in errors:
                cancelled.set()
            raise RuntimeError(f"agentrun ({model}) exited {child.returncode}: {(errors or out)[-1500:]}")
        if out.strip():
            get_run_logger().info("agentrun %s", out.strip().splitlines()[-1])


@contextmanager
def agent_sessions(*models: str):
    cancelled = Event()
    token = CANCEL.set(cancelled)
    try:
        for model in set(models):
            ensure_limit(f"axv2-{model}", 4)
        ensure_limit(LAUNCH, 1)
        yield
    except Exception as error:
        raise RuntimeError(f"Flow {flow_run.id} failed: {error}") from error
    finally:
        cancelled.set()
        CANCEL.reset(token)
