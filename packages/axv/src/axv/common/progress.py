import io
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TextIO

from rich.console import Console, Group
from rich.live import Live
from rich.progress import (
    BarColumn,
    DownloadColumn,
    MofNCompleteColumn,
    Progress,
    TaskProgressColumn,
    TextColumn,
    TimeElapsedColumn,
    TimeRemainingColumn,
)
from rich.text import Text

Report = Callable[[int, int], None]
Say = Callable[[str], None]
STEP = 1 << 20


@contextmanager
def progress_bar(stream: TextIO, label: str) -> Generator[Report]:
    console = Console(file=stream)
    columns = (TextColumn("{task.description}"), BarColumn(), TaskProgressColumn(), DownloadColumn(binary_units=True), TimeRemainingColumn())
    with Progress(*columns, console=console, transient=True, disable=not console.is_terminal) as progress:
        task = progress.add_task(label, total=None)
        shown = 0

        def report(done: int, total: int) -> None:
            nonlocal shown
            if done - shown >= STEP or done == total:
                shown = done
                progress.update(task, completed=done, total=total)

        yield report


@contextmanager
def count_bar(stream: TextIO, label: str) -> Generator[Report]:
    console = Console(file=stream)
    if not console.is_terminal:
        stream.write(label + "\n")
        stream.flush()
        yield lambda _done, _total: None
        return
    columns = (TextColumn("{task.description}"), BarColumn(), MofNCompleteColumn(), TimeElapsedColumn())
    with Progress(*columns, console=console, transient=True) as progress:
        task = progress.add_task(label, total=None)

        def report(done: int, total: int) -> None:
            progress.update(task, completed=done, total=total)

        yield report


def running_total(report: Report, total: int) -> Callable[[int], None]:
    done = 0

    def advance(amount: int) -> None:
        nonlocal done
        done += amount
        report(done, total)

    return advance


@contextmanager
def status_line(stream: TextIO, label: str) -> Generator[Say]:
    console = Console(file=stream)
    if not console.is_terminal:

        def line(text: str) -> None:
            stream.write(text + "\n")
            stream.flush()

        line(label)
        yield line
        return
    with console.status(label) as shown:
        yield shown.update


class Board:
    def __init__(self, console: Console, label: str, total: int) -> None:
        self.console = console
        self.passed = 0
        self.failed = 0
        self.bar = Progress(
            TextColumn("{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TextColumn("passed{task.fields[failed]}"),
            TimeElapsedColumn(),
            console=console,
            auto_refresh=False,
        )
        self.task = self.bar.add_task(label, total=total, failed="")
        self.running: dict[str, tuple[str, float]] = {}
        self.activity: dict[str, str] = {}
        self.lock = threading.Lock()

    @classmethod
    def silent(cls) -> "Board":
        return cls(Console(file=io.StringIO()), "", 0)

    def start(self, key: str, text: str) -> None:
        with self.lock:
            self.running[key] = (text, time.monotonic())
            self.activity.pop(key, None)
        self.line(f"{key}: {text} started", quiet=True)

    def doing(self, key: str, text: str) -> None:
        with self.lock:
            self.activity[key] = text

    def end(self, key: str, text: str) -> None:
        with self.lock:
            self.running.pop(key, None)
            self.activity.pop(key, None)
        self.line(text, quiet=False)

    def finish(self, *, ok: bool) -> None:
        with self.lock:
            if ok:
                self.passed += 1
            else:
                self.failed += 1
            failed = f", [red]{self.failed} failed[/red]" if self.failed else ""
            self.bar.update(self.task, completed=self.passed, failed=failed)

    def say(self, text: str) -> None:
        self.line(text, quiet=False)

    def line(self, text: str, *, quiet: bool) -> None:
        if not self.console.is_terminal:
            with self.lock:
                self.console.file.write(text + "\n")
                self.console.file.flush()
        elif not quiet:
            self.console.print(text, markup=False, highlight=False)

    def __rich__(self) -> Group:
        with self.lock:
            now = time.monotonic()
            rows = [self.row(key, text, now - since) for key, (text, since) in sorted(self.running.items())]
            return Group(self.bar.get_renderable(), *rows)

    def row(self, key: str, text: str, seconds: float) -> Text:
        activity = self.activity.get(key)
        doing = f" · {' '.join(activity.split())}" if activity else ""
        return Text(f"  {key}: {text}, {seconds:.0f}s{doing}", no_wrap=True, overflow="ellipsis")


@contextmanager
def task_board(stream: TextIO, label: str, total: int) -> Generator[Board]:
    console = Console(file=stream)
    board = Board(console, label, total)
    if not console.is_terminal:
        board.say(label)
        yield board
        return
    with Live(board, console=console, transient=True, refresh_per_second=4):
        yield board
