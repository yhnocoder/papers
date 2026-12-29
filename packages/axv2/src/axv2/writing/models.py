from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, PositiveInt

from ..agent import FALLBACKS, OPUS, SONNET, Model, Skill
from ..full_text import FullTextPaper
from ..grouping import Grouping
from ..notes import Note, ReadingResult

type Kind = Literal["skim", "interested", "featured"]


class ReadingPaper(FullTextPaper):
    kind: Kind
    abstract: str
    summary: str | None = None
    why: str | None = None


class ReadingTaskConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    model: Model
    fallbacks: tuple[Model, ...] = ()
    grouping: Grouping
    timeout: PositiveInt
    skill: Skill | None = None
    include_judgment: bool = False

    def with_(self, **changes):
        return type(self).model_validate(dict(self) | changes)


READING_FALLBACKS = tuple(m.with_roles(reader=m.name) for m in FALLBACKS)

SKIM = ReadingTaskConfig(
    model=SONNET.with_roles(reader="sonnet"),
    fallbacks=READING_FALLBACKS,
    grouping=Grouping(max_papers=4, max_chars=250_000),
    timeout=1800,
    include_judgment=True,
)
INTERESTED = ReadingTaskConfig(
    model=OPUS.with_roles(reader="sonnet"),
    fallbacks=READING_FALLBACKS,
    grouping=Grouping(max_papers=4, max_chars=250_000),
    timeout=3600,
)


FEATURED = ReadingTaskConfig(
    model=Model("claude-code", "claude-opus-5-5").with_roles(reader="claude-sonnet-5-6"),
    fallbacks=READING_FALLBACKS,
    grouping=Grouping(max_papers=1),
    timeout=3600,
)


@dataclass(frozen=True)
class ReadingRun:
    id: UUID
    papers: list[ReadingPaper]
    results: list[ReadingResult]
    missing: dict[str, str]

    @property
    def notes(self) -> list[Note]:
        return [r.note for r in self.results]

    @property
    def skim(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "skim"]

    @property
    def interested(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "interested"]

    def __getitem__(self, index):
        return self.results[index]

    def __iter__(self):
        return iter(self.results)

    def __len__(self):
        return len(self.results)
