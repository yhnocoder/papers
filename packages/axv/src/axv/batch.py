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
BATCH = f"""
{SELECTED}
where kind = 'new' and (
    source = 'oai' and oai_datestamp between ? and ?
    or source = 'kaggle' and first_submitted >= ? and first_submitted < ?
)
order by id
"""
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


@dataclass(frozen=True, slots=True)
class DayPapers:
    papers: list[dict[str, Any]]
    withdrawn: list[dict[str, Any]]


def batch_day(day: date) -> date:
    if day.weekday() >= SATURDAY:
        raise BatchError(f"{day.isoformat()} is a weekend day, which has no batch of its own")
    return day


def nearest_weekday(day: date, step: timedelta) -> date:
    while day.weekday() >= SATURDAY:
        day += step
    return day


def announced_on(day: date) -> tuple[date, date]:
    return batch_day(day) + timedelta(days=1), nearest_weekday(day + timedelta(days=1), timedelta(days=1))


def submitted_within(day: date) -> tuple[datetime, datetime]:
    previous = nearest_weekday(batch_day(day) - timedelta(days=1), timedelta(days=-1))
    return datetime.combine(previous, CUTOFF), datetime.combine(day, CUTOFF)


def batch_papers(files: Sequence[Path], day: date) -> DayPapers:
    query = [*announced_on(day), *submitted_within(day)]
    rows = [dict(zip(COLUMNS, row, strict=True)) for row in open_catalog(files).execute(BATCH, query).fetchall()]
    return DayPapers([paper for paper in rows if not withdrawn(paper)], [paper for paper in rows if withdrawn(paper)])


def withdrawn(paper: Mapping[str, Any]) -> bool:
    comments = paper.get("comments") or ""
    by_a_later_version = paper["version"] > 1 or ADMIN_NOTE in comments.lower()
    return by_a_later_version and WITHDRAWAL.search(comments) is not None
