from pathlib import Path
from typing import Annotated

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
def publish(folder: Path, local: Path | None = None, web: bool = False, featured: bool = False, force: bool = False):
    with working("Publishing the magazine", False):
        report = edition(folder, featured).publish(local=local, force=force)
    console.print(report.day, f"{report.uploaded} objects uploaded" if report.published else "already published")
    if web:
        typeset(report.day, local=local)


@commands.command("web")
def typeset(day: str, local: Path | None = None, force: bool = False):
    with working("Typesetting the magazine", False):
        updated = publish_web(day, local=local, force=force)
    console.print(day, "Web edition published" if updated else "Web edition up to date")


@commands.command("publish-featured", help="Publish completed drafts in the local library or restore Interested notes.")
def publish_featured_command(
    day: str,
    base: Annotated[str, typer.Option(help="Day revision used for selection")],
    add: Annotated[list[str] | None, typer.Option(help="Paper version and pinned draft hash, separated by @")] = None,
    remove: Annotated[list[str] | None, typer.Option(help="Paper version to restore to Interested")] = None,
):
    from ..config import library_dir
    from ..featured import publish_featured, selections

    drafts = {}
    for item in add or ():
        name, sep, revision = item.partition("@")
        if not sep or name in drafts:
            raise ValueError(f"Expected a unique paper@revision: {item}")
        drafts[name] = revision
    if not drafts and not remove:
        drafts = selections(day, library_dir(), base=base)
    report = publish_featured(day, drafts, base=base, remove=remove)
    print(report.revision)
