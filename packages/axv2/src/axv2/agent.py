import json
import os
import re
import shutil
import signal
import subprocess
import sys
from collections.abc import Callable
from contextlib import ExitStack, contextmanager, suppress
from contextvars import ContextVar
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory, TemporaryFile
from threading import Event
from typing import Literal, Self

from prefect import Task, get_run_logger
from prefect.client.orchestration import get_client
from prefect.client.schemas.actions import GlobalConcurrencyLimitCreate
from prefect.concurrency.sync import concurrency
from prefect.exceptions import ObjectAlreadyExists, ObjectNotFound
from prefect.runtime import flow_run, task_run
from prefect.variables import Variable
from pydantic import BaseModel, ConfigDict, field_validator
from pydantic.dataclasses import dataclass

from .config import cache_dir
from .feature_progress import stopping
from .recovery import track_child
from .usage import account, record_usage

type Runtime = Literal["claude-code", "codex", "dsh"]
LAUNCH = "axv2-agent-launch"
CANCEL = ContextVar[Event]("cancel")


@dataclass(frozen=True)
class Model:
    runtime: Runtime
    name: str
    effort: str | None = None
    roles: tuple[tuple[str, str], ...] = ()

    def with_roles(self, **roles: str) -> Self:
        return replace(self, roles=tuple(sorted(roles.items())))

    @property
    def reader(self) -> str | None:
        return dict(self.roles).get("reader")


OPUS = Model("claude-code", "opus")
SONNET = Model("claude-code", "sonnet")
ASTRA = Model("codex", "gpt-6.3-astra", "medium")
FLASH = Model("dsh", "deepseek-flash")
FALLBACKS = (ASTRA, FLASH)


class AgentError(RuntimeError):
    pass


class MissingOutput(ValueError):
    pass


def as_model(model: str | Model) -> Model:
    return Model("claude-code", model) if isinstance(model, str) else model


def save_failure(raw: Path, index: int, model: Model) -> None:
    logger = get_run_logger()
    try:
        if not raw.is_file() or not raw.stat().st_size:
            return
        folder = cache_dir() / "failures" / str(task_run.id)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        name = re.sub(r"[^A-Za-z0-9._-]", "_", model.name)
        target = folder / f"{index:02}-{name}.jsonl"
        raw.chmod(0o600)
        shutil.move(raw, target)
        logger.warning("Agent 原始日志：%s", target)
    except OSError as error:
        logger.warning("未能保存 Agent 原始日志：%s", error)


@account("Task")
def run_with_fallback[T](primary: str | Model, fallbacks: tuple[Model, ...], execute: Callable[[Path, Model], T]) -> T:
    first = as_model(primary)
    models = [first, *(m for m in fallbacks if (m.runtime, m.name) != (first.runtime, first.name))]
    logger = get_run_logger()
    cancelled = CANCEL.get(Event())
    for i, model in enumerate(models):
        if cancelled.is_set() or stopping():
            raise InterruptedError("Flow interrupted")
        logger.info("Agent %d/%d · %s / %s", i + 1, len(models), model.runtime, model.name)
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / "work"
            folder.mkdir()
            try:
                return execute(folder, model)
            except Exception as exc:
                save_failure(root / "raw.jsonl", i + 1, model)
                if not isinstance(exc, (AgentError, MissingOutput)) or i + 1 == len(models):
                    raise
                logger.warning("%s failed: %s. Switching to %s", model.name, exc, models[i + 1].name)
    raise AssertionError("Missing primary model")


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


def model_tag(model: str | Model) -> str:
    return f"axv2-{as_model(model).name}"


def batch_task(task: Task, model: str | Model, stage: str, index: int, total: int, size: int, *, force: bool) -> Task:
    unit = "paper" if size == 1 else "papers"
    name = f"{stage} {index:02}/{total:02} · {size} {unit}"
    return task.with_options(tags=[*task.tags, model_tag(model)], task_run_name=name, refresh_cache=force)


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
    folder: Path,
    skill: Skill,
    model: Model,
    timeout: int,
    *,
    expect: list[str],
    allow_web: bool = False,
    on_tick=None,
) -> None:
    if os.getenv("AXV2_OFFLINE") == "1":
        raise RuntimeError("Cannot launch agentrun in offline mode")
    skill.write(folder)
    runtime = model.runtime
    reviewer = model.reader
    provider = "claude" if runtime == "claude-code" else runtime
    stopped = f"axv2_{provider}_blocked"
    limit_message = f"{provider.title()} limit reached. After reset, run prefect variable unset {stopped} before retry."
    prompt = "读 skill/SKILL.md，按它做。只在当前目录读写。"
    if model.roles:
        prompt += " 子 Agent 角色和指定模型：" + "，".join(f"{k}={v}" for k, v in model.roles)
    options = ["--effort", model.effort] if model.effort else []
    if runtime == "codex":
        options.extend(["--env", f"TMPPREFIX={folder}/.zsh"])
        if model.roles:
            prompt += ' 使用 spawn_agent，fork_turns="none"。'
            if model.effort:
                prompt += f' reasoning_effort="{model.effort}"。'
    elif runtime == "claude-code":
        options.extend(["--env", "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1"])
        if reviewer and reviewer.startswith("claude-sonnet-"):
            options.extend(["--env", f"ANTHROPIC_DEFAULT_SONNET_MODEL={reviewer}"])
    command = [
        "agentrun",
        runtime,
        "--cwd",
        str(folder),
        "--model",
        model.name,
        *options,
        "--network",
        "full" if allow_web else "none",
        "--timeout",
        str(timeout),
        *([] if model.roles else ["--no-subagents"]),
        "--path",
        str(Path(sys.executable).parent),
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--raw",
        str(folder.parent / "raw.jsonl"),
        "--expect",
        json.dumps({"files": expect}),
        "--format",
        "jsonl",
        "--prompt",
        prompt,
    ]
    cancelled = CANCEL.get(Event())
    if cancelled.is_set() or stopping():
        raise InterruptedError("Flow interrupted")
    with TemporaryFile() as output, TemporaryFile() as errors, ExitStack() as stack:
        with concurrency(LAUNCH, strict=True, lease_duration=60):
            if cancelled.is_set() or stopping():
                raise InterruptedError("Flow interrupted")
            if Variable.get(stopped):
                raise AgentError(limit_message)
            try:
                child = subprocess.Popen(
                    command,
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=errors,
                    start_new_session=True,
                )
            except OSError:
                cancelled.set()
                raise
            stack.enter_context(track_child(child.pid, folder))
            stack.callback(terminate, child)
        try:
            while child.poll() is None:
                if cancelled.is_set() or stopping():
                    raise InterruptedError("Flow interrupted")
                if on_tick:
                    on_tick()
                with suppress(subprocess.TimeoutExpired):
                    child.wait(timeout=0.3)
        finally:
            output.seek(0)
            end = {}
            for line in output:
                with suppress(ValueError):
                    event = json.loads(line)
                    if event.get("type") == "end":
                        end = event
            record_usage(model.name, end)
        if child.returncode and end.get("result"):
            get_run_logger().warning("%s 最终回复：%s", model.name, end["result"])
        if child.returncode == 4:
            with concurrency(LAUNCH, strict=True, lease_duration=60):
                Variable.set(stopped, True, overwrite=True)
            raise AgentError(limit_message)
        if child.returncode:
            errors.seek(max(0, errors.tell() - 1500))
            detail = end.get("detail") or errors.read().decode(errors="replace")
            delivery = end.get("delivery")
            if delivery and delivery["status"] == "failed":
                problems = ", ".join(f"{e['path']} ({e['reason']})" for e in delivery["errors"])
                detail = f"{detail} · {delivery['ready']}/{delivery['expected']} files ready · {problems}"
            message = f"agentrun ({model.name}) exited {child.returncode}: {detail[-1500:]}"
            if child.returncode < 0 or child.returncode in (130, 143):
                raise InterruptedError(message)
            raise AgentError(message)


@contextmanager
def agent_sessions(*models: str | Model):
    cancelled = Event()
    token = CANCEL.set(cancelled)
    try:
        for model in set(models):
            ensure_limit(f"tag:{model_tag(model)}", 4)
        ensure_limit(LAUNCH, 1)
        yield
    except Exception as error:
        raise RuntimeError(f"Flow {flow_run.id} failed: {error}") from error
    finally:
        cancelled.set()
        CANCEL.reset(token)
