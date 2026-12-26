import argparse
import json
import re
import shutil
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from axv2.catalog import Manifest, Scope
from axv2.catalog.config import directory, settings
from axv2.catalog.store import inspect_part, save_manifest
from axv2.catalog.sync import verify

LEGACY = re.compile(r"data/(?:base-\d{4}-\d{2}-\d{2}|\d{4}-\d{2}|daily/\d{4}-\d{2}-\d{2}-[1-9]\d*)\.parquet")


def order(path: Path) -> tuple:
    if path.parent.name == "daily":
        day, number = path.stem.rsplit("-", 1)
        return 1, day, int(number)
    return 0, path.name, 0


def migrate(source: Path, root: Path, start_from: date | None = None) -> Manifest:
    target = directory(root)
    if target.exists() or source.resolve() in target.parents:
        raise ValueError(f"Choose a new destination outside the source: {target}")
    state = source / "state.json"
    saved = state.read_bytes()
    last = json.loads(saved)["last_run"]
    detail = last["detail"]
    if (
        last["command"] != "harvest"
        or last["result"] != "ok"
        or detail["dry_run"]
        or detail["invalid"]["count"]
        or detail["pages"] < 1
    ):
        raise ValueError("Expected a successful harvest with no invalid records")
    requested = date.fromisoformat(detail["requested_from"])
    if start_from and start_from > requested:
        raise ValueError("Do not skip any part of the last scan")
    scope = Scope.model_validate(settings())
    files = sorted((source / "data").rglob("*.parquet"), key=order)
    if not any(f.parent == source / "data" for f in files):
        raise ValueError("Missing base Parquet")
    target.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)
        parts = []
        for path in files:
            relative = path.relative_to(source).as_posix()
            if not LEGACY.fullmatch(relative) or not path.resolve().is_relative_to(source.resolve()):
                raise ValueError(f"Unexpected file {relative}")
            dest = stage / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, dest)
            parts.append(inspect_part(dest, relative))
        manifest = Manifest(
            scope=scope,
            checked_at=datetime.fromisoformat(last["at"]),
            next_from=start_from or requested,
            last_harvest={k: detail[k] for k in ("pages", "seen", "deleted", "written", "invalid")},
            files=parts,
        )
        verify(stage, manifest)
        if saved != state.read_bytes() or set(files) != set((source / "data").rglob("*.parquet")):
            raise RuntimeError("Source changed during migration")
        save_manifest(stage, manifest)
        stage.rename(target)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build an independent local axv2 catalog from a frozen axv directory")
    parser.add_argument("source", type=Path, help="directory containing state.json and data/")
    parser.add_argument("--dir", type=Path, required=True, help="destination parent for the new date version")
    parser.add_argument("--from", dest="start", type=date.fromisoformat, help="optionally rescan from an earlier date")
    args = parser.parse_args()
    print(migrate(args.source, args.dir, args.start).model_dump_json(indent=2))
