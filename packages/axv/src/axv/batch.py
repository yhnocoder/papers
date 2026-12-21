import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from axv.catalog.lookup import COLUMNS, SELECTED
from axv.catalog.query import open_catalog
from axv.common.errors import AxvError

CUTOFF = time(14, 0, tzinfo=ZoneInfo("America/New_York"))
SATURDAY = 5
WHERE = """
where kind = 'new' and (
    source = 'oai' and oai_datestamp = ?
    or source = 'kaggle' and first_submitted >= ? and first_submitted < ?
)
"""
BATCH = f"{SELECTED}{WHERE}order by id"
LATEST = "select max(oai_datestamp) from catalog"
LISTED = f"select * from catalog{WHERE}and id not in (select unnest(?::varchar[]))\norder by id, version"  # noqa: S608
WHOLE = r"(?:paper|manuscript|submission|preprint|article|version|work|draft|document|entry)"
SUBJECT = rf"(?:this|the|our|my|current|previous)\s+(?:[\w-]+\s+){{0,2}}{WHOLE}\b"
PAPER = rf"(?:{SUBJECT}|it\b)"
NOW_OR_SINCE = r"(?:is|are|has\s+been|have\s+been|is\s+being|are\s+being|being|needs?\s+to\s+be|should\s+be|must\s+be|will\s+be)"
WITHDRAWAL = re.compile(
    rf"""
    ^\W*(?:arxiv\s+admin\s+note:\s*)?(?:{WHOLE}\s+)?(?:withdraw|withdrawn|withdrawal|withdrawing|retracted)\b
    | \b(?:{SUBJECT}\s+(?:[\w-]+\s+){{0,2}}|it\s+){NOW_OR_SINCE}\s+(?:\w+\s+)?(?:withdrawn|retracted)\b
    | \b(?:needs?\s+to|has\s+to|should|must)\s+be\s+(?:withdrawn|retracted)\b
    | \b(?:withdraw|withdraws|withdrawn|withdrawing|retract|retracts|retracting)\s+{PAPER}
    | \b(?:request|requests|requested|requesting)\s+(?:for\s+)?(?:the\s+|a\s+)?(?:\w+\s+)?(?:withdrawal|retraction)\b
    | \b(?:withdrawal|retraction)\s+(?:is\s+)?requested\b
    | \b{WHOLE}\s+(?:withdrawal|retraction)\b
    | \bwithdrawn\s+by\s+(?:the\s+)?(?:authors?|arxiv)\b
    | \b(?:we|i)\s+(?:are|am)\s+withdrawing\b
    | \bauthors?\s+withdraws?\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
ADMIN_NOTE = "arxiv admin note"


class BatchError(AxvError):
    pass


class CatalogBehindError(BatchError):
    pass


@dataclass(frozen=True, slots=True)
class DayPapers:
    papers: list[dict[str, Any]]
    withdrawn: list[dict[str, Any]]


def batch_day(day: date) -> date:
    if day.weekday() >= SATURDAY:
        raise BatchError(f"{day.isoformat()} is a {day.strftime('%A')}, and arXiv announces no batch on weekends")
    return day


def previous_weekday(day: date) -> date:
    day -= timedelta(days=1)
    while day.weekday() >= SATURDAY:
        day -= timedelta(days=1)
    return day


def submitted_within(day: date) -> tuple[datetime, datetime]:
    closing = previous_weekday(batch_day(day))
    return datetime.combine(previous_weekday(closing), CUTOFF), datetime.combine(closing, CUTOFF)


def batch_query(day: date) -> list[object]:
    return [day, *submitted_within(day)]


def batch_papers(files: Sequence[Path], day: date) -> DayPapers:
    connection = open_catalog(files)
    rows = [dict(zip(COLUMNS, row, strict=True)) for row in connection.execute(BATCH, batch_query(day)).fetchall()]
    if not rows:
        raise no_batch(connection.execute(LATEST).fetchone(), day)
    return DayPapers([paper for paper in rows if not withdrawn(paper)], [paper for paper in rows if withdrawn(paper)])


def no_batch(latest: tuple[Any, ...] | None, day: date) -> BatchError:
    reached: date | None = latest[0] if latest else None
    if reached is None or reached < day:
        held = "no paper" if reached is None else f"the papers arXiv announced up to {reached.isoformat()}"
        return CatalogBehindError(
            f"the catalog holds {held}, so not the batch of {day.isoformat()} yet; bring the local copy up to date with axv catalog pull,"
            " once the scheduled harvest has added that day"
        )
    return BatchError(f"arXiv made no announcement on {day.isoformat()}, so {day.isoformat()} has no batch")


def withdrawn(paper: Mapping[str, Any]) -> bool:
    comments = paper.get("comments") or ""
    by_a_later_version = paper["version"] > 1 or ADMIN_NOTE in comments.lower()
    return by_a_later_version and WITHDRAWAL.search(comments) is not None


def batch_listing(files: Sequence[Path], day: date) -> tuple[str, list[object]]:
    left_out = [paper["id"] for paper in batch_papers(files, day).withdrawn]
    return LISTED, [*batch_query(day), left_out]
