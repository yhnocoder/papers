import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

from rich.filesize import decimal
from rich.text import Text

from ..display import console, count, errors, table
from .text import Source


@dataclass
class Result:
    name: str
    source: Source | None = None
    origin: str | None = None
    path: Path | None = None
    size: int | None = None
    error: str | None = None


def show(rows: list[Result], as_json: bool, dry_run: bool = False):
    if as_json or not sys.stdout.isatty():
        print(json.dumps({"dry_run": dry_run, "papers": [asdict(r) for r in rows]}, default=str, ensure_ascii=False))
        return
    console.print(
        Text.assemble(("Papers  ", "bold"), (str(len(rows)), "cyan"), ("  dry run" if dry_run else "", "yellow"))
    )
    grid = table("paper", "source", "origin", "size")
    grid.columns[0].style = "cyan"
    grid.columns[3].justify = "right"
    for row in rows:
        grid.add_row(
            row.name,
            (row.source or "auto").upper(),
            Text("failed", style="red") if row.error else row.origin,
            decimal(row.size) if row.size is not None else "—",
        )
    console.print(grid)
    console.print()
    cached = sum(r.origin == "local" for r in rows)
    downloaded = sum(r.origin in ("arXiv", "R2") for r in rows)
    failed = sum(bool(r.error) for r in rows)
    summary = (
        f"{cached} cached  ·  {len(rows) - cached} would fetch"
        if dry_run
        else f"{len(rows) - failed} ready  ·  {cached} cached  ·  {downloaded} downloaded"
    )
    if failed:
        summary += f"  ·  {failed} failed"
    console.print(summary, style="yellow" if dry_run or failed else "green")
    paths = [r.path for r in rows if r.path]
    if paths:
        path = paths[0]
        if len(paths) > 1:
            path = path.parent.parent if path.is_file() else path.parent
        console.print(str(path), style="dim")


def failure(name: str, error: Exception) -> Result:
    errors.print(Text.assemble(("✗ ", "red"), (name, "bold"), "  ", str(error)))
    return Result(name, error=str(error))


def show_figures(name: str, rows: list[dict]) -> None:
    console.print(Text.assemble(("Figures  ", "bold"), (name, "cyan"), (f"  ·  {len(rows)}", "dim")))
    for row in rows:
        console.print()
        console.print(
            Text.assemble(
                (row["label"], "bold"),
                ("  " + row["id"], "cyan"),
                ("  ·  " + count(len(row["images"]), "image"), "dim"),
            )
        )
        if row["caption"]:
            console.print(row["caption"])
        for file in row.get("files", []):
            console.print(file["src"], style="cyan")
            console.print(file["path"], style="dim")
