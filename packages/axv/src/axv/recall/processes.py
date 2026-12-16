import os
import signal
import subprocess
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import IO, cast

STOP_GRACE_SECONDS = 10
REAPER = """
import os, signal, sys, time
groups = set()
for line in sys.stdin:
    (groups.add if line[0] == "+" else groups.discard)(int(line[1:]))
def alive(group):
    try:
        os.killpg(group, 0)
    except OSError:
        return False
    return True
for sent in (signal.SIGTERM, signal.SIGKILL):
    for group in groups:
        try:
            os.killpg(group, sent)
        except OSError:
            pass
    deadline = time.monotonic() + 5
    while any(alive(group) for group in groups) and time.monotonic() < deadline:
        time.sleep(0.1)
    groups = {group for group in groups if alive(group)}
    if not groups:
        break
"""


@dataclass(frozen=True, slots=True)
class Ended:
    code: int | None
    stopped: bool
    unstarted: OSError | None = None


class Children:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.running: set[int] = set()
        self.stopping = threading.Event()
        self.reaper = subprocess.Popen([sys.executable, "-c", REAPER], stdin=subprocess.PIPE, start_new_session=True, text=True)  # noqa: S603

    def run(self, command: list[str], events: IO[bytes], errors: Path, on_line: Callable[[bytes], None]) -> Ended:
        with self.lock:
            if self.stopping.is_set():
                return Ended(None, stopped=True)
            with errors.open("wb") as written:
                try:
                    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=written, start_new_session=True)  # noqa: S603
                except OSError as error:
                    return Ended(None, stopped=False, unstarted=error)
            self.running.add(child.pid)
            self.tell(f"+{child.pid}")
        try:
            for line in cast("IO[bytes]", child.stdout):
                events.write(line)
                events.flush()
                on_line(line)
            child.wait()
        finally:
            with self.lock:
                self.running.discard(child.pid)
                self.tell(f"-{child.pid}")
        return Ended(child.returncode, stopped=self.stopping.is_set())

    def tell(self, line: str) -> None:
        stdin = cast("IO[str]", self.reaper.stdin)
        try:
            stdin.write(line + "\n")
            stdin.flush()
        except (BrokenPipeError, ValueError):
            return

    def stop(self) -> None:
        with self.lock:
            if self.stopping.is_set():
                return
            self.stopping.set()
            groups = set(self.running)
        signal_groups(groups, signal.SIGTERM)
        timer = threading.Timer(STOP_GRACE_SECONDS, self.kill_remaining)
        timer.daemon = True
        timer.start()

    def kill_remaining(self) -> None:
        with self.lock:
            groups = set(self.running)
        signal_groups(groups, signal.SIGKILL)

    def close(self) -> None:
        cast("IO[str]", self.reaper.stdin).close()
        self.reaper.wait()


def signal_groups(groups: set[int], sent: signal.Signals) -> None:
    for group in groups:
        try:
            os.killpg(group, sent)
        except OSError:
            continue
