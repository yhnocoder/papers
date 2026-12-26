import csv
import json
import sys
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from rich.filesize import decimal
from rich.text import Text

from ..display import console, count, table
from .config import VERSION
from .harvest import HarvestPlan, HarvestReport
from .kaggle import ImportReport
from .records import Change
from .sync import Status, Transfer


def timestamp(value: datetime | None) -> str:
    return value.astimezone(UTC).strftime("%Y-%m-%d %H:%M") if value else "—"


def show_status(report: Status) -> None:
    console.print(Text.assemble(("catalog  ", "dim"), (VERSION, "bold cyan")))
    console.print(Text.assemble(("folder   ", "dim"), str(report.folder)))
    console.print()
    grid = table("source", "files", "checked (UTC)", "next from")
    grid.add_row("local", str(report.files), timestamp(report.checked_at), str(report.next_from or "—"))
    if report.remote:
        remote = report.remote
        grid.add_row("R2", str(remote["files"]), timestamp(remote["checked_at"]), str(remote["next_from"]))
    console.print(grid)
    console.print()
    if report.files:
        console.print(f"{report.papers:,} papers  ·  {report.versions:,} versions  ·  latest metadata {report.latest}")
    else:
        console.print("No local catalog. Run axv2 catalog pull to download a published copy.", style="yellow")
    if report.remote:
        pending = len(report.remote["missing"])
        if pending:
            console.print(
                f"↓ {count(pending, 'file')} to download  ·  {decimal(report.remote['bytes'])}", style="yellow"
            )
        elif report.checked_at != report.remote["checked_at"]:
            console.print("Files match. Run axv2 catalog pull to update the harvest time.", style="yellow")
        else:
            console.print("✓ In sync with R2", style="green")
    last = report.remote["last_harvest"] if report.remote else report.last_harvest
    if last:
        added = sum(sum(counts.values()) for counts in last["written"].values())
        console.print(
            f"Last harvest  {count(last['pages'], 'page')}  ·  {last['seen']:,} checked  ·  {added:,} added",
            style="dim",
        )


def show(action: str, result: Status | Transfer | HarvestReport | HarvestPlan | ImportReport, as_json: bool):
    if as_json or not sys.stdout.isatty():
        print(result.model_dump_json(indent=2))
        return
    if isinstance(result, Status):
        show_status(result)
        return
    dry = getattr(result, "dry_run", False)
    mark = ("• ", "yellow") if dry else ("✓ ", "green")
    console.print(
        Text.assemble(mark, (action, "bold"), (f"  {VERSION}", "cyan"), ("  dry run" if dry else "", "yellow"))
    )
    if isinstance(result, Transfer):
        console.print(f"  {count(len(result.files), 'file')}  ·  {decimal(result.bytes)}  ·  {result.reused} reused")
        if not result.changed:
            console.print("  Already up to date", style="dim")
        for path in result.files[:8]:
            console.print(f"  {path}", style="dim")
        if len(result.files) > 8:
            console.print(f"  … and {len(result.files) - 8} more", style="dim")
    elif isinstance(result, ImportReport):
        console.print(f"  {result.folder}", style="dim")
        if not dry:
            console.print(
                f"  {result.scanned:,} scanned  ·  {result.imported:,} imported  ·  {result.skipped:,} skipped"
            )
    elif isinstance(result, HarvestPlan):
        console.print(f"  {result.target}  ·  from {result.requested_from}")
    else:
        console.print(
            f"  {count(result.pages, 'page')}  ·  {result.seen:,} checked  ·  {result.duplicates:,} known  ·  {result.deleted:,} deleted"
        )
        if result.written:
            grid = table("date", "new", "replacement")
            for day, counts in sorted(result.written.items()):
                grid.add_row(day, str(counts["new"]), str(counts["replacement"]))
            console.print(grid)
        else:
            console.print("  No new versions")
        console.print(f"  Next scan from {result.next_from}", style="dim")


def export(columns: Sequence[str], rows: Iterable[Sequence[Any]], layout: str):
    writer = csv.writer(sys.stdout)
    if layout == "csv":
        writer.writerow(columns)
    for row in rows:
        if layout == "csv":
            writer.writerow(
                [json.dumps(v, ensure_ascii=False, default=str) if isinstance(v, (list, dict)) else v for v in row]
            )
        else:
            print(json.dumps(dict(zip(columns, row, strict=True)), default=str, ensure_ascii=False))


def papers(rows: list[Change], layout: str):
    if layout != "table":
        export(list(Change.model_fields), (list(row.model_dump(mode="json").values()) for row in rows), layout)
        return
    grid = table("paper", "category", "title")
    grid.expand = True
    grid.columns[0].width = max((len(row.name) for row in rows), default=13)
    grid.columns[0].no_wrap = True
    grid.columns[0].style = "cyan"
    grid.columns[1].width = min(18, max(8, max((len(r.cats[0]) for r in rows), default=0)))
    grid.columns[1].no_wrap = True
    grid.columns[1].style = "dim"
    grid.columns[2].ratio = 1
    grid.columns[2].no_wrap = True
    for row in rows:
        grid.add_row(row.name, row.cats[0], row.title)
    if rows:
        console.print(grid)
    console.print(count(len(rows), "paper"), style="dim")


def sql(columns: list[str], rows: Iterable[Sequence[Any]], layout: str):
    if layout != "table":
        export(columns, rows, layout)
        return
    grid = table(*columns)
    for column in grid.columns:
        column.no_wrap = True
    total = 0
    for total, row in enumerate(rows, 1):
        if total <= 30:
            grid.add_row(*("—" if value is None else str(value) for value in row))
    console.print(grid)
    console.print(count(total, "row") + ("  ·  showing first 30" if total > 30 else ""), style="dim")
