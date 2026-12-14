from collections.abc import Iterable, Mapping
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Any

from axv.catalog.config import Scope
from axv.catalog.record import Record
from axv.catalog.text import one_line, optional_line, paragraphs

UNREADABLE = "cannot be read as a record in the arXivRaw format"


def record_of(fields: Mapping[str, Any], versions: Iterable[tuple[str, str]], datestamp: str, scope: Scope, source: str) -> Record | None:
    cats = tuple((fields.get("categories") or "").split())
    if scope.categories.isdisjoint(cats):
        return None
    numbered = sorted((int(label.removeprefix("v")), parsedate_to_datetime(created)) for label, created in versions)
    if not numbered:
        return None
    (_, first_submitted), (version, submitted) = numbered[0], numbered[-1]
    if not scope.covers(cats, first_submitted):
        return None
    return Record(
        id=fields["id"],
        version=version,
        submitted=submitted,
        first_submitted=first_submitted,
        oai_datestamp=date.fromisoformat(datestamp),
        title=one_line(fields.get("title")),
        authors=one_line(fields.get("authors")),
        abstract=paragraphs(fields.get("abstract")),
        cats=cats,
        comments=optional_line(fields.get("comments")),
        license=optional_line(fields.get("license")),
        journal_ref=optional_line(fields.get("journal-ref")),
        doi=optional_line(fields.get("doi")),
        source=source,
    )
