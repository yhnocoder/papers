from pathlib import Path

import typer

from ..day import Day
from ..display import console, working
from .web import publish_web

commands = typer.Typer(no_args_is_help=True, help="Export a Day, publish it, or typeset a published issue.")


def edition(folder: Path, featured: bool) -> Day:
    day = Day.load(folder)
    return day.with_featured() if featured else day


@commands.command("export")
def export(folder: Path, out: Path, featured: bool = False):
    with working("Preparing the magazine", False):
        path = edition(folder, featured).export_magazine(out)
    console.print(str(path))


@commands.command("publish")
def publish(folder: Path, local: Path | None = None, web: bool = False, featured: bool = False):
    with working("Publishing the magazine", False):
        report = edition(folder, featured).publish(local=local)
    console.print(report.day, f"{report.uploaded} objects uploaded" if report.published else "already published")
    if web:
        typeset(report.day, local=local)


@commands.command("web")
def typeset(day: str, local: Path | None = None, force: bool = False):
    with working("Typesetting the magazine", False):
        updated = publish_web(day, local=local, force=force)
    console.print(day, "Web edition published" if updated else "Web edition up to date")
