from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import TextIO

from rich.console import Console
from rich.progress import BarColumn, DownloadColumn, Progress, TaskProgressColumn, TextColumn, TimeRemainingColumn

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
