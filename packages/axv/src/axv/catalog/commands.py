import argparse
import json
import shlex
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date
from itertools import islice
from pathlib import Path
from typing import Any, Protocol, cast

from rich.console import Group, RenderableType
from rich.text import Text

from axv.batch import LATEST, batch_listing
from axv.catalog.config import local_directory, read_bucket, read_scope
from axv.catalog.harvest import harvested
from axv.catalog.kaggle import SnapshotError, read_snapshot, require_snapshot
from axv.catalog.oai import OAI_SITE, Page, pages
from axv.catalog.query import FORMATS, KINDS, answer, listing, open_catalog
from axv.catalog.record import Record
from axv.catalog.remote import RemoteStore, open_remote
from axv.catalog.store import BASE_PATTERN, STATE, Held, Holding, Store, StoreError, base_name, key_columns, state_text
from axv.catalog.sync import SyncError, pull_plan, push_plan
from axv.common.config import VARIABLE, find_config
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.exits import PAPERS_FAILED
from axv.common.help import DescribedHelpFormatter, filled, grouped
from axv.common.output import write_result
from axv.common.pacing import pacing_of
from axv.common.progress import Say, progress_bar, running_total, status_line
from axv.papers.target import TargetError
from axv.pipeline.runtime.asked import day_of
from axv.pipeline.runtime.phrases import counted

EXIT_INVALID = PAPERS_FAILED
EXAMPLES = 10
CATALOG_DESCRIPTION = """\
The catalog holds the metadata of every arXiv paper in the categories of the
config, one row per version. A scheduled harvest adds each day's batch to the
bucket; the stages read a local copy, pulled from the bucket."""
GROUPS = (
    ("look", ("status", "list DATE", "sql QUERY")),
    ("bring up to date", ("pull", "push", "harvest")),
    ("build", ("import kaggle FILE",)),
)
STATUS_DESCRIPTION = (
    "Show the latest batch the local copy holds and the latest the bucket holds, which data files the local copy lacks,"
    " and how the last harvest of the bucket went. Reading the bucket needs its credentials; without them only the local copy is shown."
)
DIR_HELP = "the folder of the local copy; otherwise dir in [catalog] of the config, then the axv cache"
LIST_KINDS = """\
without --kind:
  the papers axv recall DATE judges: the new papers arXiv announced on DATE,
  less those withdrawn. A paper the catalog took from Kaggle, which does not
  say when arXiv announced it, counts for DATE if it was submitted from 14:00
  New York time on the second weekday before DATE to 14:00 on the weekday
  before.

with --kind:
  every row whose OAI datestamp is DATE, of that kind: new is the first row
  the catalog holds of a paper, replacement every later one.

"""


def configure(commands: Any) -> None:  # noqa: ANN401
    catalog = commands.add_parser(
        "catalog",
        help="look at, bring up to date, or build the catalog of paper metadata",
        description=CATALOG_DESCRIPTION,
        formatter_class=DescribedHelpFormatter,
    )
    config = argparse.ArgumentParser(add_help=False)
    config.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    dry_run = argparse.ArgumentParser(add_help=False)
    dry_run.add_argument("--dry-run", action="store_true", help="show what would be written, without the slow work, any request to arXiv, or writing anything")
    catalog_commands = catalog.add_subparsers(dest="catalog_command", metavar="COMMAND")
    status = catalog_commands.add_parser(
        "status",
        parents=[config],
        help="how far the local copy and the bucket reach, and how the last harvest went",
        description=filled(STATUS_DESCRIPTION),
        formatter_class=DescribedHelpFormatter,
    )
    status.add_argument("--dir", type=Path, metavar="DIR", help=DIR_HELP)
    status.set_defaults(run=run_status)
    listed = catalog_commands.add_parser(
        "list",
        parents=[config],
        help="the papers of the batch of DATE, the same ones axv recall DATE judges",
        description="List the papers of the batch of DATE from the local copy of the catalog.",
        epilog=LIST_KINDS,
        formatter_class=DescribedHelpFormatter,
    )
    listed.add_argument("date", type=listed_day, metavar="DATE", help="the day arXiv lists the batch under, written YYYY-MM-DD")
    listed.add_argument("--kind", choices=KINDS, help="list every row of that kind whose OAI datestamp is DATE instead; see below")
    listed.add_argument("--format", choices=FORMATS, default="jsonl", help="jsonl and csv carry every row; table is for reading")
    listed.add_argument("--dir", type=Path, metavar="DIR", help=DIR_HELP)
    listed.set_defaults(run=run_list)
    sql = catalog_commands.add_parser("sql", parents=[config], help="any query over the local copy")
    sql.add_argument("query", metavar="QUERY", help="one SQL statement; the rows are in the view named catalog")
    sql.add_argument("--format", choices=FORMATS, default=FORMATS[0], help="table is for reading; jsonl and csv carry every row")
    sql.add_argument("--dir", type=Path, metavar="DIR", help=DIR_HELP)
    sql.set_defaults(run=run_sql)
    pull = catalog_commands.add_parser("pull", parents=[config, dry_run], help="download from the bucket what the local copy lacks")
    pull.add_argument("--dir", type=Path, metavar="DIR", help=DIR_HELP)
    pull.set_defaults(run=run_pull)
    push = catalog_commands.add_parser("push", parents=[config, dry_run], help="upload to the bucket what it lacks of the local copy")
    push.add_argument("--dir", type=Path, metavar="DIR", help=DIR_HELP)
    push.set_defaults(run=run_push)
    harvest = catalog_commands.add_parser("harvest", parents=[config, dry_run], help="add from arXiv the days the local copy lacks (--remote: the bucket's)")
    place = harvest.add_mutually_exclusive_group()
    place.add_argument("--dir", type=Path, metavar="DIR", help="the folder holding the catalog; otherwise dir in the config, then the axv cache")
    place.add_argument("--remote", action="store_true", help="read and write the catalog in the bucket named in the config, without a local copy")
    harvest.set_defaults(run=run_harvest)
    importing = catalog_commands.add_parser("import", help="build a new catalog from the Kaggle snapshot")
    sources = importing.add_subparsers(dest="source", metavar="SOURCE")
    kaggle = sources.add_parser("kaggle", parents=[config, dry_run], help="the arXiv metadata snapshot published on Kaggle")
    kaggle.add_argument("snapshot", type=Path, metavar="FILE", help="the downloaded zip, or the json file inside it")
    kaggle.add_argument(
        "--dir", type=Path, metavar="DIR", help="the folder to build in, empty or not there yet; otherwise dir in the config, then the axv cache"
    )
    kaggle.set_defaults(run=import_kaggle)
    grouped(catalog, catalog_commands, GROUPS)


def listed_day(text: str) -> date:
    try:
        return day_of(text)
    except TargetError as error:
        raise argparse.ArgumentTypeError(str(error)) from None


def import_kaggle(options: argparse.Namespace, environment: Environment) -> int:
    scope = read_scope(find_config(options.config, environment))
    store = Store(local_directory(options.dir, options.config, environment))
    require_room(store)
    file = environment.directory / options.snapshot
    if options.dry_run:
        require_snapshot(file)
        planned = {"dry_run": True, "files": [str(store.folder / name) for name in (BASE_PATTERN, STATE)]}
        write_result(environment.stdout, planned)
        return 0
    with progress_bar(environment.stderr, "Reading the snapshot") as report:
        snapshot = read_snapshot(file, scope, report)
    if snapshot.latest_datestamp is None:
        raise SnapshotError(f"{file}: no valid record is in scope, so there is nothing to build a catalog from")
    summary = {
        "scanned": snapshot.scanned,
        "records": len(snapshot.records),
        "latest_datestamp": snapshot.latest_datestamp.isoformat(),
        "invalid": invalid_summary(snapshot.invalid),
        "dry_run": False,
        "files": [str(store.folder / name) for name in (base_name(snapshot.latest_datestamp), STATE)],
    }
    build(store, base_name(snapshot.latest_datestamp), snapshot.records, summary, environment)
    write_result(environment.stdout, summary)
    return EXIT_INVALID if snapshot.invalid else 0


class Place(Protocol):
    def shown(self, name: str = ...) -> str: ...

    def held(self) -> Held: ...

    def daily_name(self, day: date) -> str: ...

    def add(self, name: str, records: Sequence[Record]) -> None: ...

    def write_state(self, state: Mapping[str, Any]) -> None: ...


def harvest_place(options: argparse.Namespace, environment: Environment) -> Place:
    if options.remote:
        return RemoteStore(open_remote(read_bucket(find_config(options.config, environment)), environment.variables, environment.now))
    return Store(local_directory(options.dir, options.config, environment))


def run_harvest(options: argparse.Namespace, environment: Environment) -> int:
    scope = read_scope(find_config(options.config, environment))
    store = harvest_place(options, environment)
    with status_line(environment.stderr, f"Reading what {store.shown()} holds"):
        held = store.held()
    if held.latest_datestamp is None:
        advice = " Upload one first with axv catalog push" if options.remote else " Build it first with axv catalog import"
        raise StoreError(f"{store.shown()} holds no catalog; harvest continues one that exists.{advice}")
    name = store.daily_name(environment.now().astimezone(UTC).date())
    summary: dict[str, Any] = {"requested_from": held.latest_datestamp.isoformat(), "dry_run": options.dry_run}
    if options.dry_run:
        write_result(environment.stdout, {**summary, "files": [store.shown(name), store.shown(STATE)]})
        return 0
    with status_line(environment.stderr, f"Requesting the records changed since {held.latest_datestamp.isoformat()} from arXiv") as say:
        read = pages(held.latest_datestamp, scope, pacing_of(environment).paced(environment.fetch, OAI_SITE))
        result = harvested(told(read, say), held.versions)
        files = [store.shown(name)] if result.records else []
        summary |= {"pages": result.pages, "seen": result.seen, "deleted": result.deleted, "written": result.written}
        summary |= {"invalid": invalid_summary(result.invalid), "files": [*files, store.shown(STATE)]}
        if result.records:
            say(f"Writing {store.shown(name)}")
            store.add(name, result.records)
        say(f"Writing {store.shown(STATE)}")
        store.write_state({"last_run": {"command": "harvest", "result": "ok", "at": environment.now().isoformat(timespec="seconds"), "detail": summary}})
    write_result(environment.stdout, summary)
    return EXIT_INVALID if result.invalid else 0


def told(read: Iterable[Page], say: Say) -> Iterator[Page]:
    seen = 0
    for number, page in enumerate(read, start=1):
        seen += page.seen
        say(f"Read page {number} from arXiv, {seen} records so far")
        yield page


def run_pull(options: argparse.Namespace, environment: Environment) -> int:
    remote = open_remote(read_bucket(find_config(options.config, environment)), environment.variables, environment.now)
    store = Store(local_directory(options.dir, options.config, environment))
    if store.holding() is Holding.OTHER:
        raise StoreError(f"{store.folder} holds files that do not belong to a catalog; pull only writes into a catalog, or an empty folder")
    plan = pull_plan(remote.files(), store.sizes(), remote.name)
    names = [*plan.missing, *([STATE] if plan.state else [])]
    summary: dict[str, Any] = {"remote": remote.name, "downloaded": len(plan.missing), "bytes": sum(plan.missing.values())}
    summary |= {"already_there": plan.present, "only_local": plan.only_local, "dry_run": options.dry_run, "files": [str(store.folder / name) for name in names]}
    if options.dry_run:
        write_result(environment.stdout, summary)
        return 0
    with progress_bar(environment.stderr, "Downloading the catalog") as report:
        advance = running_total(report, summary["bytes"])
        for name, size in plan.missing.items():
            with store.writing(name) as partial:
                remote.download(name, partial, advance)
                if partial.stat().st_size != size:
                    raise SyncError(f"{remote.name}/{name} arrived with {partial.stat().st_size} bytes instead of {size}")
    if plan.state:
        store.write_state(json.loads(remote.read(STATE)))
    latest = store.held().latest_datestamp
    summary["latest_datestamp"] = None if latest is None else latest.isoformat()
    write_result(environment.stdout, summary)
    return 0


def run_push(options: argparse.Namespace, environment: Environment) -> int:
    remote = open_remote(read_bucket(find_config(options.config, environment)), environment.variables, environment.now)
    store = Store(local_directory(options.dir, options.config, environment))
    plan = push_plan(store.sizes(), remote.files(), remote.name, store.shown())
    state = store.read_state() if plan.missing else None
    names = [*plan.missing, *([] if state is None else [STATE])]
    summary: dict[str, Any] = {"remote": remote.name, "uploaded": len(plan.missing), "bytes": sum(plan.missing.values()), "already_there": plan.present}
    summary |= {"dry_run": options.dry_run, "files": [f"{remote.name}/{name}" for name in names]}
    if not options.dry_run:
        with progress_bar(environment.stderr, "Uploading the catalog") as report:
            advance = running_total(report, summary["bytes"])
            for name in plan.missing:
                remote.create(name, (store.folder / name).read_bytes(), advance)
        if state is not None:
            remote.replace(STATE, state_text(state).encode())
    write_result(environment.stdout, summary)
    return 0


def run_sql(options: argparse.Namespace, environment: Environment) -> int:
    files = catalog_held(options, environment)
    answer(open_catalog(files), options.query, options.format, environment.stdout)
    return 0


def run_list(options: argparse.Namespace, environment: Environment) -> int:
    files = catalog_held(options, environment)
    query, parameters = listing(options.date, options.kind) if options.kind else batch_listing(files, options.date)
    answer(open_catalog(files), query, options.format, environment.stdout, parameters)
    return 0


def catalog_held(options: argparse.Namespace, environment: Environment) -> list[Path]:
    folder = local_directory(options.dir, options.config, environment)
    files = Store(folder).data_files()
    if not files:
        raise StoreError(f"{folder} holds no catalog; bring a copy there with axv catalog pull, or build one with axv catalog import")
    return files


def reach(files: Sequence[Path]) -> str | None:
    found = open_catalog(files).execute(LATEST).fetchone() if files else None
    return None if found is None or found[0] is None else found[0].isoformat()


def run_status(options: argparse.Namespace, environment: Environment) -> int:
    store = Store(local_directory(options.dir, options.config, environment))
    files = store.data_files()
    local: dict[str, Any] = {"folder": str(store.folder), "files": len(files), "latest_batch": reach(files), "last_run": last_run(store.read_state())}
    shown: dict[str, Any] = {"local": local, "bucket": bucket_status(options, environment, store)}
    write_result(environment.stdout, shown, status_view)
    return 0


def last_run(state: Mapping[str, Any] | None) -> dict[str, Any] | None:
    held = None if state is None else state.get("last_run")
    if not isinstance(held, Mapping):
        return None
    run = cast("Mapping[str, Any]", held)
    detail = cast("Mapping[str, Any]", run.get("detail") or {})
    return {"command": run.get("command"), "result": run.get("result"), "at": run.get("at"), "written": detail.get("written")}


def bucket_status(options: argparse.Namespace, environment: Environment, store: Store) -> dict[str, Any]:
    try:
        remote = open_remote(read_bucket(find_config(options.config, environment)), environment.variables, environment.now)
        with status_line(environment.stderr, f"Asking {remote.name} what it holds"):
            there = remote.files()
            plan = pull_plan(there, store.sizes(), remote.name)
            lacking: list[date] = [day for name in plan.missing for day in remote.key_columns(name)["oai_datestamp"]]
            state = json.loads(remote.read(STATE)) if plan.state else None
    except AxvError as error:
        return {"error": str(error)}
    shared = [day for name in store.sizes() if name in there and name != STATE for day in key_columns(store.folder / name)["oai_datestamp"]]
    held = [*lacking, *shared]
    latest = max(held) if held else None
    return {
        "name": remote.name,
        "latest_batch": None if latest is None else latest.isoformat(),
        "lacking_here": list(plan.missing),
        "last_run": last_run(state),
    }


def status_view(shown: Mapping[str, Any]) -> RenderableType:
    local, bucket = shown["local"], shown["bucket"]
    lines = [Text.assemble("This machine: ", (local["folder"], "cyan"))]
    lines.append(Text(f"  the latest batch it holds: {local['latest_batch'] or 'none'}; {counted(local['files'], 'data file')}"))
    if "error" in bucket:
        lines += [Text("The bucket:"), Text(f"  cannot be read: {bucket['error']}", style="yellow")]
    else:
        lines += [Text.assemble("The bucket: ", (bucket["name"], "cyan")), Text(f"  the latest batch it holds: {bucket['latest_batch'] or 'none'}")]
        if bucket["lacking_here"]:
            lines.append(Text(f"  this machine lacks {counted(len(bucket['lacking_here']), 'data file')} of it; axv catalog pull brings them", style="yellow"))
        else:
            lines.append(Text("  this machine holds all of it", style="green"))
        harvested = bucket["last_run"]
        if harvested is None:
            lines.append(Text("  no harvest is recorded"))
        else:
            style = "green" if harvested["result"] == "ok" else "red"
            days = cast("Mapping[str, Mapping[str, int]]", harvested["written"] or {})
            written = ", ".join(f"{day}: {counted(held['new'], 'new paper')}" for day, held in days.items()) or "nothing new"
            lines.append(Text(f"  last {harvested['command']}: {harvested['result']} at {harvested['at']}; {written}", style=style))
    return Group(*lines)


def build(store: Store, name: str, records: Sequence[Record], summary: Mapping[str, Any], environment: Environment) -> None:
    store.add(name, records)
    store.write_state({"last_run": {"command": "import kaggle", "result": "ok", "at": environment.now().isoformat(timespec="seconds"), "detail": summary}})


def require_room(store: Store) -> None:
    match store.holding():
        case Holding.CATALOG:
            raise StoreError(
                f"{store.folder} already holds a catalog; import only writes into an empty folder. To start over: rm -r {shlex.quote(str(store.folder))}"
            )
        case Holding.OTHER:
            raise StoreError(f"{store.folder} is not empty; import only writes into an empty folder, or one that does not exist yet")
        case Holding.NOTHING:
            return


def invalid_summary(invalid: Mapping[str, list[str]]) -> dict[str, Any]:
    if not invalid:
        return {"count": 0}
    problems = Counter(problem for found in invalid.values() for problem in found)
    examples = [f"{key}: {'; '.join(found)}" for key, found in islice(invalid.items(), EXAMPLES)]
    return {"count": len(invalid), "problems": dict(problems.most_common()), "examples": examples}
