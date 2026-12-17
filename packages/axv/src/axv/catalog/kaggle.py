import io
import json
import zipfile
from collections.abc import Callable, Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, cast

from axv.catalog.config import Scope
from axv.catalog.raw import UNREADABLE, record_of
from axv.catalog.record import Record
from axv.common.errors import AxvError

MEMBER = "arxiv-metadata-oai-snapshot.json"
LINE_START = b'{"id":"'
FIRST_NUMBERED_MONTH = (2007, 4)
LAST_NUMBERED_MONTH = (2099, 12)
ID_MONTH = slice(len(LINE_START), len(LINE_START) + 4)


class SnapshotError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Snapshot:
    scanned: int
    records: list[Record]
    invalid: dict[str, list[str]]

    @property
    def latest_datestamp(self) -> date | None:
        return max((record.oai_datestamp for record in self.records), default=None)


def read_snapshot(path: Path, scope: Scope, report: Callable[[int, int], None]) -> Snapshot:
    earliest = earliest_id_month(scope.start)
    scanned = done = 0
    records: list[Record] = []
    invalid: dict[str, list[str]] = {}
    with opened(path) as (size, lines):
        for line in lines:
            scanned += 1
            done += len(line)
            report(done, size)
            if not line.startswith(LINE_START):
                raise SnapshotError(f"{path}: line {scanned} does not start with {LINE_START.decode()}")
            if earliest is not None and (not line[ID_MONTH].isdigit() or line[ID_MONTH] < earliest):
                continue
            try:
                record = record_from(json.loads(line), scope)
            except (ValueError, KeyError, TypeError, AttributeError):
                invalid[f"line {scanned}"] = [UNREADABLE]
                continue
            if record is None:
                continue
            problems = record.problems()
            if problems:
                invalid[f"{record.id}v{record.version}"] = problems
            else:
                records.append(record)
    return Snapshot(scanned, records, invalid)


def require_snapshot(path: Path) -> None:
    with opened(path):
        pass


def earliest_id_month(start: date) -> bytes | None:
    year, month = divmod(start.year * 12 + start.month - 2, 12)
    if not FIRST_NUMBERED_MONTH <= (year, month + 1) <= LAST_NUMBERED_MONTH:
        return None
    return f"{year % 100:02d}{month + 1:02d}".encode()


@contextmanager
def opened(path: Path) -> Generator[tuple[int, Iterable[bytes]]]:
    if not zipfile.is_zipfile(path):
        with path.open("rb") as handle:
            yield path.stat().st_size, handle
        return
    with zipfile.ZipFile(path) as archive:
        if MEMBER not in archive.namelist():
            raise SnapshotError(f"{path}: the zip does not contain {MEMBER}")
        with archive.open(MEMBER) as member, io.BufferedReader(cast("zipfile.ZipExtFile", member), buffer_size=1 << 20) as handle:
            yield archive.getinfo(MEMBER).file_size, handle


def record_from(item: Mapping[str, Any], scope: Scope) -> Record | None:
    versions = ((listed["version"], listed["created"]) for listed in item["versions"])
    return record_of(item, versions, item["update_date"], scope, "kaggle")
