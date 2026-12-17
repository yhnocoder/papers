from collections.abc import Callable, Mapping, Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

INDENT = (0, 0, 0, 2)


def papers_summed_up(title: str, rows: Sequence[Mapping[str, Any]], marks: Callable[[Mapping[str, Any]], list[str]]) -> Group:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    for row in rows:
        grid.add_row(row["id"], Text.assemble(row["title"], ("  " + " · ".join(marks(row)), "dim")))
        grid.add_row("", Text(row["summary"], overflow="fold"))
        grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    return Group(Text(title, style="bold"), Padding(grid, INDENT))


def counts_table(title: str, counts: Mapping[str, object], style: str = "") -> Group:
    table = Table(show_header=False, box=None, padding=(0, 2, 0, 2))
    table.add_column(style=style)
    table.add_column(justify="right")
    for name, count in counts.items():
        table.add_row(name, str(count))
    return Group(Text(title, style="bold"), table)


def papers_table(title: str, rows: Sequence[Mapping[str, str]], detail: str, style: str = "bold") -> Group:
    table = Table(box=None, padding=(0, 2, 0, 2))
    for column in ("id", "title", detail):
        table.add_column(column, overflow="fold")
    for row in rows:
        table.add_row(row["id"], row["title"], row[detail])
    return Group(Text(title, style=style), table)


def spaced(parts: list[RenderableType]) -> list[RenderableType]:
    return [each for part in parts for each in (part, Text(""))][:-1]
