import io
import json
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import BinaryIO, cast

from pydantic import BaseModel

from .config import directory, settings
from .records import record_of
from .store import Manifest, Scope, save_manifest, write_part, writing

MEMBER = "arxiv-metadata-oai-snapshot.json"


class ImportReport(BaseModel):
    folder: Path
    dry_run: bool
    scanned: int = 0
    imported: int = 0
    skipped: int = 0


@contextmanager
def opened(path: Path) -> Iterator[BinaryIO]:
    if zipfile.is_zipfile(path):
        with (
            zipfile.ZipFile(path) as archive,
            archive.open(MEMBER) as member,
            io.BufferedReader(cast(zipfile.ZipExtFile, member)) as data,
        ):
            yield data
    else:
        with path.open("rb") as data:
            yield data


def import_kaggle(
    path: Path, *, root: Path, start_from: date | str, dry_run: bool = False, scope: Scope | None = None
) -> ImportReport:
    folder = directory(root)
    if folder.exists() and any(folder.iterdir()):
        raise FileExistsError(f"Import needs an empty folder: {folder}")
    scope = scope or Scope.model_validate(settings())
    start = date.fromisoformat(start_from) if isinstance(start_from, str) else start_from
    if start < scope.start:
        raise ValueError("First scan predates scope")
    report = ImportReport(folder=folder, dry_run=dry_run)
    previous_month = scope.start.replace(day=1) - timedelta(days=1)
    earliest = previous_month.strftime("%y%m").encode() if previous_month.year >= 2008 else None
    rows = {}
    with opened(path) as data:
        if dry_run:
            return report
        for number, line in enumerate(data, 1):
            report.scanned = number
            if earliest and line.startswith(b'{"id":"') and line[7:11].isdigit() and line[7:11] < earliest:
                continue
            try:
                item = json.loads(line)
                versions = ((v["version"], v["created"]) for v in item["versions"])
                row = record_of(item, versions, item["update_date"], scope, "kaggle")
                if row is None:
                    continue
                if row.id in rows:
                    raise ValueError(f"Duplicate paper {row.id}")
                rows[row.id] = row.model_dump()
            except (ValueError, KeyError, TypeError, AttributeError) as error:
                raise ValueError(f"{path}, line {number}: {error}") from error
    if not rows:
        raise ValueError("Snapshot has no records in scope")
    with writing(folder):
        if any(p.name != ".lock" for p in folder.iterdir()):
            raise FileExistsError(folder)
        part = write_part(folder, "data/base.parquet", list(rows.values()))
        save_manifest(folder, Manifest(scope=scope, checked_at=None, next_from=start, files=[part]))
    report.imported = len(rows)
    report.skipped = report.scanned - len(rows)
    return report
