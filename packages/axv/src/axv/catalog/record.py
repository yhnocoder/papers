from dataclasses import dataclass
from datetime import date, datetime

VERSION = "v2026-12-14"
SOURCES = frozenset({"kaggle", "oai"})
REQUIRED_TEXTS = ("title", "authors", "abstract")
OPTIONAL_TEXTS = ("comments", "license", "journal_ref", "doi")


@dataclass(frozen=True, slots=True)
class Record:
    id: str
    version: int
    submitted: datetime
    first_submitted: datetime
    oai_datestamp: date
    title: str
    authors: str
    abstract: str
    cats: tuple[str, ...]
    comments: str | None
    license: str | None
    journal_ref: str | None
    doi: str | None
    source: str

    def problems(self) -> list[str]:
        found: list[str] = []
        if self.version < 1:
            found.append("version is below 1")
        if self.submitted.utcoffset() is None or self.first_submitted.utcoffset() is None:
            found.append("submitted and first_submitted need a time zone")
        elif self.version == 1 and self.first_submitted != self.submitted:
            found.append("version 1 has a first_submitted different from submitted")
        elif self.first_submitted > self.submitted:
            found.append("first_submitted is later than submitted")
        found += [f"{name} is empty" for name in REQUIRED_TEXTS if not getattr(self, name).strip()]
        found += [f"{name} is blank instead of absent" for name in OPTIONAL_TEXTS if is_blank(getattr(self, name))]
        if not self.cats:
            found.append("cats is empty")
        if self.source not in SOURCES:
            found.append(f"source is not one of {sorted(SOURCES)}")
        return found


def is_blank(text: str | None) -> bool:
    return text is not None and not text.strip()
