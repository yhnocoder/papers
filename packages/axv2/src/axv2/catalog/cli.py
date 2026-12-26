import sys
from pathlib import Path
from typing import Annotated, Literal

import typer

from ..display import working
from . import display
from .config import VERSION
from .harvest import HarvestDraft, harvest
from .kaggle import import_kaggle
from .query import connect, listed
from .remote import write_credentials
from .sync import publish, pull, push, save_local, status

commands = typer.Typer(no_args_is_help=True, help=f"Query, sync and build catalog {VERSION}.")

imports = typer.Typer(no_args_is_help=True, help="Build a new local catalog.")
commands.add_typer(imports, name="import")


Root = Annotated[Path | None, typer.Option("--dir", help="Parent of the version directory.")]
Build = Annotated[Path, typer.Option("--dir", help="Parent of the version directory.")]
Json = Annotated[bool, typer.Option("--json", help="Write JSON. Automatic when piped.")]
Dry = Annotated[bool, typer.Option("--dry-run", help="Preview without writes or arXiv requests.")]
Layout = Annotated[
    Literal["table", "jsonl", "csv"] | None, typer.Option("--format", help="Table in a terminal, JSONL when piped.")
]


@commands.command("status", help="Show the local catalog. Add --remote to compare R2.")
def inspect_catalog(root: Root = None, remote: bool = False, as_json: Json = False):
    with working("Comparing R2" if remote else "Reading catalog", as_json):
        report = status(root=root, remote=remote)
    display.show("status", report, as_json)


@commands.command("list", help="List announced papers. Use --kind to select changes by OAI date.")
def list_papers(
    day: str, root: Root = None, kind: Literal["new", "replacement", "all"] | None = None, layout: Layout = None
):
    rows = listed(day, kind, root)
    display.papers(rows, layout or ("table" if sys.stdout.isatty() else "jsonl"))


@commands.command("sql", help="Run DuckDB SQL on the local catalog view.")
def query_catalog(query: str, root: Root = None, layout: Layout = None):
    with connect(root=root) as db:
        result = db.execute(query)
        columns = [col[0] for col in result.description]
        rows = (row for batch in iter(lambda: result.fetchmany(2000), []) for row in batch)
        display.sql(columns, rows, layout or ("table" if sys.stdout.isatty() else "jsonl"))


@commands.command("pull", help="Download missing published files from R2.")
def download(root: Root = None, dry_run: Dry = False, as_json: Json = False):
    with working("Checking R2" if dry_run else "Syncing from R2", as_json):
        result = pull(root=root, dry_run=dry_run)
    display.show("pull", result, as_json)


@commands.command("push", help="Publish an explicit build directory to R2.")
def upload(root: Build, dry_run: Dry = False, as_json: Json = False):
    with working("Verifying files" if dry_run else "Publishing to R2", as_json):
        result = push(root=root, dry_run=dry_run)
    display.show("push", result, as_json)


@commands.command("harvest", help="Collect changes and publish to R2 unless --local or --dry-run.")
def collect(
    local: Annotated[Path | None, typer.Option(help="Update this local experiment only.")] = None,
    replay: Annotated[
        list[Path] | None, typer.Option(help="Saved page, repeat for each page. Requires --local.")
    ] = None,
    archive: Annotated[Path | None, typer.Option(help="New directory for live responses.")] = None,
    dry_run: Dry = False,
    as_json: Json = False,
):
    if replay and not local:
        raise ValueError("--replay requires --local DIR")
    if not local and not dry_run:
        write_credentials()
    action = "harvest · local" if local else "harvest · R2"
    with working(action, as_json):
        draft = harvest(root=local, pages=replay or None, archive=archive, dry_run=dry_run)
        if isinstance(draft, HarvestDraft):
            result = save_local(draft) if local else publish(draft)
        else:
            result = draft
    display.show(action, result, as_json)


@imports.command("kaggle", help="Initialize an empty directory from a Kaggle JSONL or ZIP file.")
def build(
    path: Path,
    root: Build,
    start: Annotated[str, typer.Option("--from", help="First inclusive OAI date.")],
    dry_run: Dry = False,
    as_json: Json = False,
):
    with working("Reading Kaggle snapshot", as_json):
        result = import_kaggle(path, root=root, start_from=start, dry_run=dry_run)
    display.show("import · Kaggle", result, as_json)
