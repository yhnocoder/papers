import fcntl
import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import cast

from axv.common.errors import AxvError
from axv.pipeline.runtime.runs import LOCK, Run


class LockError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Holder:
    pid: int | None
    started_at: str | None


@contextmanager
def locked(run: Run, began: datetime) -> Generator[None]:
    with (run.work / LOCK).open("a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            pid = holder_of(lock.read()).pid
            raise LockError(f"another axv (process {pid or 'unknown'}) is judging run {run.name}; wait for it to end, or stop it") from None
        lock.seek(0)
        lock.truncate()
        lock.write(json.dumps({"pid": os.getpid(), "started_at": began.isoformat(timespec="seconds")}))
        lock.flush()
        yield


def holder(run: Run) -> Holder | None:
    try:
        lock = (run.work / LOCK).open(encoding="utf-8")
    except FileNotFoundError:
        return None
    with lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return holder_of(lock.read())
        fcntl.flock(lock, fcntl.LOCK_UN)
        return None


def holder_of(text: str) -> Holder:
    if text.strip().isdigit():
        return Holder(int(text), None)
    try:
        written = json.loads(text)
    except ValueError:
        return Holder(None, None)
    if not isinstance(written, dict):
        return Holder(None, None)
    fields = cast("dict[str, object]", written)
    pid, started_at = fields.get("pid"), fields.get("started_at")
    return Holder(pid if isinstance(pid, int) else None, started_at if isinstance(started_at, str) else None)
