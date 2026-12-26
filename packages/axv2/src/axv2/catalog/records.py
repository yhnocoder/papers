import re
from collections.abc import Iterable, Mapping
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Literal

from pydantic import model_validator

from axv2.papers import Paper

from .store import Scope


class Record(Paper):
    title: str
    authors: str
    cats: list[str]
    comments: str | None
    abstract: str

    @property
    def paper(self) -> Paper:
        return Paper(id=self.id, version=self.version)


class Row(Record):
    submitted: datetime
    first_submitted: datetime
    oai_datestamp: date
    license: str | None
    journal_ref: str | None
    doi: str | None
    source: Literal["oai", "kaggle"]

    @model_validator(mode="after")
    def validate_row(self):
        if self.submitted.utcoffset() is None or self.first_submitted.utcoffset() is None:
            raise ValueError("Submission dates require a time zone")
        if self.first_submitted > self.submitted or (self.version == 1 and self.first_submitted != self.submitted):
            raise ValueError("Inconsistent submission dates")
        if not self.cats or not all(value.strip() for value in (self.title, self.authors, self.abstract)):
            raise ValueError("Incomplete metadata")
        return self


class Change(Row):
    kind: Literal["new", "replacement"]


PARAGRAPH_BREAK = re.compile(r"\n(?=\s)")


def one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def optional_line(text: str | None) -> str | None:
    return one_line(text) or None


def paragraphs(text: str | None) -> str:
    lines = (one_line(part) for part in PARAGRAPH_BREAK.split(text or ""))
    return "\n".join(line for line in lines if line)


def record_of(
    fields: Mapping[str, Any],
    versions: Iterable[tuple[str, str]],
    datestamp: str,
    scope: Scope,
    source: Literal["kaggle", "oai"],
) -> Row | None:
    cats = one_line(fields.get("categories")).split()
    if not cats:
        raise ValueError("Missing categories")
    if scope.categories.isdisjoint(cats):
        return None
    numbered = sorted((int(label.removeprefix("v")), parsedate_to_datetime(created)) for label, created in versions)
    if not numbered:
        raise ValueError("Missing version history")
    (_, first_submitted), (version, submitted) = numbered[0], numbered[-1]
    if first_submitted.astimezone(UTC).date() < scope.start:
        return None
    return Row(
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
