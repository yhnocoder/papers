from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, PositiveInt

from ..agent import Skill
from ..full_text import FullTextPaper
from ..grouping import Grouping
from ..notes import Note, ReadingResult

type Kind = Literal["skim", "interested"]


class ReadingPaper(FullTextPaper):
    kind: Kind
    abstract: str
    summary: str | None = None
    why: str | None = None


class ReadingTaskConfig(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    model: str
    grouping: Grouping
    timeout: PositiveInt
    reviewer: str | None = None
    skill: Skill | None = None
    include_judgment: bool = False

    def with_(self, **changes):
        return type(self).model_validate(dict(self) | changes)


SKIM = ReadingTaskConfig(
    model="sonnet",
    grouping=Grouping(max_papers=4, max_chars=250_000),
    timeout=1800,
    reviewer="sonnet",
    include_judgment=True,
)
INTERESTED = ReadingTaskConfig(
    model="opus", grouping=Grouping(max_papers=4, max_chars=250_000), timeout=3600, reviewer="sonnet"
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
