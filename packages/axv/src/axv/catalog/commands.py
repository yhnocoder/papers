import argparse
import json
import shlex
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import UTC, date
from itertools import islice
from pathlib import Path
from typing import Any, Protocol

from axv.catalog.config import local_directory, read_bucket, read_scope
from axv.catalog.harvest import harvested
from axv.catalog.kaggle import SnapshotError, read_snapshot, require_snapshot
from axv.catalog.oai import Page, pages
from axv.catalog.query import FORMATS, KINDS, answer, listing, open_catalog
from axv.catalog.record import Record
from axv.catalog.remote import RemoteStore, open_remote
from axv.catalog.store import BASE_PATTERN, STATE, Held, Holding, Store, StoreError, base_name, state_text
from axv.catalog.sync import SyncError, pull_plan, push_plan
from axv.config import VARIABLE, find_config
from axv.environment import Environment
from axv.pacing import pacing_of
from axv.progress import Say, progress_bar, running_total, status_line
from axv.sites import OAI_SITE

EXIT_INVALID = 3
EXAMPLES = 10


def configure(commands: Any) -> None:  # noqa: ANN401
    catalog = commands.add_parser("catalog", help="the catalog of paper metadata")
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    shared.add_argument("--dry-run", action="store_true", help="show what would be written, without the slow work, any request to arXiv, or writing anything")
    catalog_commands = catalog.add_subparsers(dest="catalog_command", required=True, metavar="COMMAND")
    importing = catalog_commands.add_parser("import", help="build a new catalog from an existing dataset")
    sources = importing.add_subparsers(dest="source", required=True, metavar="SOURCE")
    kaggle = sources.add_parser("kaggle", parents=[shared], help="the arXiv metadata snapshot published on Kaggle")
    kaggle.add_argument("snapshot", type=Path, metavar="FILE", help="the downloaded zip, or the json file inside it")
    kaggle.add_argument(
        "--dir", type=Path, metavar="DIR", help="the folder to build in, empty or not there yet; otherwise dir in the config, then the axv cache"
    )
    kaggle.set_defaults(run=import_kaggle)
    harvest = catalog_commands.add_parser("harvest", parents=[shared], help="bring the catalog up to date from arXiv")
    place = harvest.add_mutually_exclusive_group()
    place.add_argument("--dir", type=Path, metavar="DIR", help="the folder holding the catalog; otherwise dir in the config, then the axv cache")
    place.add_argument("--remote", action="store_true", help="read and write the catalog in the bucket named in the config, without a local copy")
    harvest.set_defaults(run=run_harvest)
    pull = catalog_commands.add_parser("pull", parents=[shared], help="download what the local copy of the catalog lacks")
    pull.add_argument("--dir", type=Path, metavar="DIR", help="the folder of the local copy; otherwise dir in the config, then the axv cache")
    pull.set_defaults(run=run_pull)
    push = catalog_commands.add_parser("push", parents=[shared], help="upload what the bucket lacks of the local copy of the catalog")
    push.add_argument("--dir", type=Path, metavar="DIR", help="the folder of the local copy; otherwise dir in the config, then the axv cache")
    push.set_defaults(run=run_push)
    sql = catalog_commands.add_parser("sql", parents=[shared], help="query the local copy of the catalog")
    sql.add_argument("query", metavar="QUERY", help="one SQL statement; the rows are in the view named catalog")
    sql.add_argument("--dir", type=Path, metavar="DIR", help="the folder holding the catalog; otherwise dir in the config, then the axv cache")
    sql.add_argument("--format", choices=FORMATS, default=FORMATS[0], help="table is for reading; jsonl and csv carry every row")
    sql.set_defaults(run=run_sql)
    listed = catalog_commands.add_parser("list", parents=[shared], help="list the papers of one day from the local copy of the catalog")
    listed.add_argument("--date", type=date.fromisoformat, required=True, metavar="DATE", help="the OAI datestamp of the rows, written YYYY-MM-DD")
    listed.add_argument("--kind", choices=KINDS, default=KINDS[0], help="new is the first row the catalog holds of a paper; replacement is every later one")
    listed.add_argument("--dir", type=Path, metavar="DIR", help="the folder holding the catalog; otherwise dir in the config, then the axv cache")
    listed.add_argument("--format", choices=FORMATS, default="jsonl", help="jsonl and csv carry every row; table is for reading")
    listed.set_defaults(run=run_list)


def import_kaggle(options: argparse.Namespace, environment: Environment) -> int:
    scope = read_scope(find_config(options.config, environment))
    store = Store(local_directory(options.dir, options.config, environment))
    require_room(store)
    file = environment.directory / options.snapshot
    if options.dry_run:
        require_snapshot(file)
        planned = {"dry_run": True, "files": [str(store.folder / name) for name in (BASE_PATTERN, STATE)]}
        environment.stdout.write(json.dumps(planned, ensure_ascii=False) + "\n")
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
    environment.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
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
        environment.stdout.write(json.dumps({**summary, "files": [store.shown(name), store.shown(STATE)]}, ensure_ascii=False) + "\n")
        return 0
    with status_line(environment.stderr, f"Requesting the records changed since {held.latest_datestamp.isoformat()} from arXiv") as say:
        read = pages(held.latest_datestamp, scope, pacing_of(environment).paced(environment.get, OAI_SITE))
        result = harvested(told(read, say), held.versions)
        files = [store.shown(name)] if result.records else []
        summary |= {"pages": result.pages, "seen": result.seen, "deleted": result.deleted, "written": result.written}
        summary |= {"invalid": invalid_summary(result.invalid), "files": [*files, store.shown(STATE)]}
        if result.records:
            say(f"Writing {store.shown(name)}")
            store.add(name, result.records)
        say(f"Writing {store.shown(STATE)}")
        store.write_state({"last_run": {"command": "harvest", "result": "ok", "at": environment.now().isoformat(timespec="seconds"), "detail": summary}})
    environment.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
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
        environment.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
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
    environment.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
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
    environment.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
    return 0


def run_sql(options: argparse.Namespace, environment: Environment) -> int:
    return asked(options, environment, options.query, [])


def run_list(options: argparse.Namespace, environment: Environment) -> int:
    return asked(options, environment, *listing(options.date, options.kind))


def asked(options: argparse.Namespace, environment: Environment, query: str, parameters: Sequence[object]) -> int:
    folder = local_directory(options.dir, options.config, environment)
    files = Store(folder).data_files()
    if not files:
        raise StoreError(f"{folder} holds no catalog; name another folder with --dir, or build one there with axv catalog import")
    if options.dry_run:
        environment.stdout.write(json.dumps({"dry_run": True, "files": []}) + "\n")
        return 0
    answer(open_catalog(files), query, options.format, environment.stdout, parameters)
    return 0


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
