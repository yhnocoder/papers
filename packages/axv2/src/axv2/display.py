from collections.abc import Iterator
from contextlib import contextmanager

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

console = Console(markup=False, highlight=False)
errors = Console(stderr=True, markup=False, highlight=False)


@contextmanager
def working(action: str, as_json: bool) -> Iterator[None]:
    with Progress(
        SpinnerColumn(),
        TextColumn("{task.description}", markup=False),
        TimeElapsedColumn(),
        console=errors,
        transient=True,
        disable=as_json or not console.is_terminal or not errors.is_terminal,
    ) as progress:
        progress.add_task(action, total=None)
        yield


def table(*names: str) -> Table:
    result = Table(box=None, padding=(0, 1), pad_edge=False, header_style="bold", collapse_padding=False)
    for name in names:
        result.add_column(name, overflow="ellipsis")
    return result


def count(n: int, unit: str) -> str:
    return f"{n:,} {unit}" if n == 1 else f"{n:,} {unit}s"
