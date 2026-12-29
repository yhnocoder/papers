import fcntl
import os
import signal
import subprocess
import sys
from contextlib import contextmanager, suppress
from contextvars import ContextVar
from pathlib import Path
from uuid import UUID

ACTIVE = ContextVar[Path]("active_run")


def reclaim(folder: Path):
    from prefect.client.orchestration import get_client
    from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterId
    from prefect.exceptions import ObjectNotFound
    from prefect.states import Cancelled

    ids = [UUID(f.name[5:]) for f in folder.glob("flow-*")]
    if not ids:
        return
    for marker in folder.glob("child-*"):
        pid = int(marker.name.split("-")[1])
        command = subprocess.run(["ps", "-p", str(pid), "-o", "command="], capture_output=True, text=True, check=False)
        if f"--cwd {marker.read_text()} " in command.stdout:
            with suppress(ProcessLookupError):
                if os.getpgid(pid) == pid:
                    os.killpg(pid, signal.SIGTERM)
    with get_client(sync_client=True) as client:
        client.read_flow_run(UUID(folder.name))
        query = FlowRunFilter(id=FlowRunFilterId(any_=ids))
        reason = "axv2 process exited before completion"
        for task in client.read_task_runs(flow_run_filter=query):
            if not task.state or not task.state.is_final():
                client.set_task_run_state(task.id, Cancelled(message=reason), force=True)
        for run_id in ids:
            with suppress(ObjectNotFound):
                run = client.read_flow_run(run_id)
                if not run.state or not run.state.is_final():
                    client.set_flow_run_state(run_id, Cancelled(message=reason), force=True)
    discard(folder)


def discard(folder: Path):
    for file in folder.iterdir():
        file.unlink()
    folder.rmdir()


@contextmanager
def guard():
    from httpx import HTTPError
    from prefect import get_run_logger
    from prefect.context import FlowRunContext
    from prefect.exceptions import PrefectException
    from prefect.runtime import flow_run
    from prefect.settings import get_current_settings

    ctx = FlowRunContext.get()
    if not ctx:
        yield
        return
    parent = ACTIVE.get(None)
    if parent is not None:
        (parent / f"flow-{flow_run.id}").touch()
        yield
        return
    home = get_current_settings().home / "axv-runs"
    home.mkdir(exist_ok=True, parents=True)
    for previous in home.iterdir():
        if not (previous / f"flow-{previous.name}").is_file():
            continue
        try:
            with (previous / "owner").open() as handle:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                reclaim(previous)
                get_run_logger().info("已清理异常退出的运行 %s", previous.name)
        except (BlockingIOError, FileNotFoundError):
            continue
        except (OSError, RuntimeError, ValueError, PrefectException, HTTPError) as error:
            get_run_logger().warning("清理 %s 失败：%s", previous.name, error)
    folder = home / str(flow_run.id)
    folder.mkdir(mode=0o700)
    with (folder / "owner").open("x") as owner:
        fcntl.flock(owner, fcntl.LOCK_EX)
        (folder / f"flow-{flow_run.id}").touch()
        watcher = subprocess.Popen(
            [sys.executable, __file__, str(folder)],
            stdin=subprocess.PIPE,
            pass_fds=(owner.fileno(),),
            start_new_session=True,
            env=dict(os.environ, PREFECT_API_URL=str(ctx.client.api_url)),
        )
        token = ACTIVE.set(folder)
        try:
            yield
        finally:
            ACTIVE.reset(token)
            if watcher.stdin:
                with suppress(BrokenPipeError):
                    watcher.stdin.write(b"done")
                    watcher.stdin.close()
            watcher.wait()
            discard(folder)


@contextmanager
def track_child(pid: int, cwd: Path):
    folder = ACTIVE.get(None)
    marker = folder / f"child-{pid}" if folder else None
    if marker:
        marker.write_text(str(cwd))
    try:
        yield
    finally:
        if marker:
            marker.unlink(missing_ok=True)


if __name__ == "__main__" and not sys.stdin.buffer.read():
    reclaim(Path(sys.argv[1]))
