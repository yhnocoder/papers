import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from axv.catalog.query import open_catalog
from axv.errors import AxvError

CUTOFF = time(14, 0, tzinfo=ZoneInfo("America/New_York"))
SATURDAY = 5
FIELDS = ("id", "title", "authors", "cats", "comments", "abstract")
COLUMNS: tuple[str, ...] = (*FIELDS, "version")
BATCH = """
select id, title, authors, cats, comments, abstract, version from catalog
where kind = 'new' and first_submitted >= ? and first_submitted < ?
order by md5(id || ?)
"""
NAMED = """
select id, title, authors, cats, comments, abstract, version from catalog
where id in (select unnest(?))
qualify row_number() over (partition by id order by version desc, oai_datestamp desc) = 1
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
class Chosen:
    papers: list[dict[str, Any]]
    withdrawn: list[dict[str, Any]]


def batch_window(day: date) -> tuple[datetime, datetime]:
    if day.weekday() >= SATURDAY:
        raise BatchError(f"{day.isoformat()} is a weekend day, which has no batch of its own")
    previous = day - timedelta(days=1)
    while previous.weekday() >= SATURDAY:
        previous -= timedelta(days=1)
    return datetime.combine(previous, CUTOFF), datetime.combine(day, CUTOFF)


def batch_papers(files: Sequence[Path], day: date) -> Chosen:
    start, end = batch_window(day)
    rows = [dict(zip(COLUMNS, row, strict=True)) for row in open_catalog(files).execute(BATCH, [start, end, day.isoformat()]).fetchall()]
    return Chosen([paper for paper in rows if not withdrawn(paper)], [paper for paper in rows if withdrawn(paper)])


def named_papers(files: Sequence[Path], ids: Sequence[str]) -> dict[str, dict[str, Any]]:
    rows = open_catalog(files).execute(NAMED, [list(ids)]).fetchall()
    return {paper["id"]: paper for paper in (dict(zip(COLUMNS, row, strict=True)) for row in rows)}


def withdrawn(paper: Mapping[str, Any]) -> bool:
    comments = paper.get("comments") or ""
    by_a_later_version = paper["version"] > 1 or ADMIN_NOTE in comments.lower()
    return by_a_later_version and WITHDRAWAL.search(comments) is not None
