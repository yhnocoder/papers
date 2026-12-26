from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import duckdb

from axv2.papers import Paper, paper_names

from .records import Change, Record
from .store import snapshot
from .withdrawal import withdrawn

CUTOFF = time(14, tzinfo=ZoneInfo("America/New_York"))
COLUMNS = ", ".join(Record.model_fields)


@dataclass(frozen=True)
class MissingPaper:
    id: str
    version: int | None
    available: list[int]


class PapersNotFound(LookupError):
    def __init__(self, missing: list[MissingPaper]):
        self.missing = missing
        super().__init__(missing)

    def __str__(self):
        lines = [f"{len(self.missing)} unavailable in local catalog"]
        for item in self.missing:
            name = f"{item.id}v{item.version}" if item.version else item.id
            versions = ", ".join(f"v{v}" for v in item.available)
            reason = f"available: {versions}" if versions else "not found"
            lines.append(f"  {name}  {reason}")
        return "\n".join(lines)


def connect(*, root: Path | None = None) -> duckdb.DuckDBPyConnection:
    return _connect(root, None)


def _connect(root: Path | None, day: date | None) -> duckdb.DuckDBPyConnection:
    manifest, paths = snapshot(root)
    if day and day < manifest.scope.start:
        raise ValueError(f"Catalog starts on {manifest.scope.start}")
    if day and day > manifest.next_from:
        raise LookupError(f"Local catalog only checked through {manifest.next_from}, requested {day}")
    db = duckdb.connect()
    db.execute("set TimeZone = 'UTC'")
    db.read_parquet(paths).create_view("versions")
    db.execute("""
        create view catalog as
        select *, case when version = min(version) over (partition by id)
                       then 'new' else 'replacement' end as kind
        from versions
    """)
    return db


def previous_weekday(day: date) -> date:
    day -= timedelta(days=1)
    while day.weekday() >= 5:
        day -= timedelta(days=1)
    return day


def listing(day: date, kind: str | None) -> tuple[str, list]:
    if kind is not None:
        if kind not in ("new", "replacement", "all"):
            raise ValueError(f"Invalid change kind: {kind}")
        return (
            "select * from catalog where oai_datestamp = ? and (? = 'all' or kind = ?) order by id, version",
            [day, kind, kind],
        )
    if day.weekday() >= 5:
        raise ValueError(f"No arXiv announcements on weekends: {day}")
    end = previous_weekday(day)
    return (
        """
        select * from catalog
        where kind = 'new' and (
            (source = 'oai' and oai_datestamp = ?)
            or (source = 'kaggle' and first_submitted >= ? and first_submitted < ?)
        ) order by id
        """,
        [day, datetime.combine(previous_weekday(end), CUTOFF), datetime.combine(end, CUTOFF)],
    )


def listed(day: date | str, kind: str | None, root: Path | None) -> list[Change]:
    if isinstance(day, str):
        day = date.fromisoformat(day)
    query, params = listing(day, kind)
    with _connect(root, day) as db:
        result = db.execute(query, params)
        columns = [column[0] for column in result.description]
        rows = [Change(**dict(zip(columns, row, strict=True))) for row in result.fetchall()]
    if kind is None:
        return [r for r in rows if not withdrawn(r.version, r.comments)]
    return rows


def announced(day: date | str, *, root: Path | None = None) -> list[Record]:
    return [Record(**r.model_dump(include=set(Record.model_fields))) for r in listed(day, None, root)]


def changes(
    day: date | str, *, kind: Literal["new", "replacement", "all"] = "all", root: Path | None = None
) -> list[Change]:
    return listed(day, kind, root)


def lookup(papers: list[str] | list[Paper], *, root: Path | None = None) -> list[Record]:
    names = paper_names(papers)
    if not names:
        return []
    ids = [name.partition("v")[0] for name in names]
    with connect(root=root) as db:
        rows = db.execute(
            f"select {COLUMNS} from versions where id in (select unnest(?)) order by version", [ids]
        ).fetchall()
    found: dict[str, dict[int, Record]] = {}
    for row in rows:
        record = Record(**dict(zip(Record.model_fields, row, strict=True)))
        found.setdefault(record.id, {})[record.version] = record
    missing = []
    records = []
    for name, identifier in zip(names, ids, strict=True):
        versions = found.get(identifier, {})
        requested = name.partition("v")[2]
        version = int(requested) if requested else max(versions, default=None)
        if version is None or version not in versions:
            missing.append(MissingPaper(identifier, version, list(versions)))
        else:
            records.append(versions[version])
    if missing:
        raise PapersNotFound(missing)
    return records
