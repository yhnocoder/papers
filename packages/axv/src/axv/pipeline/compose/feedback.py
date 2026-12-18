from collections.abc import Iterable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError

from axv.common.errors import AxvError

UNSURE = "unsure"
TIER_KIND = "tier"


class FeedbackError(AxvError):
    pass


class Feedback(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    seq: int
    paper: str
    kind: Literal["tier", "note_error"]
    tier: Literal["featured", "interested", "related", "out", "unsure"] | None
    comment: str | None
    created_at: datetime


FEEDBACK = TypeAdapter(Feedback)


class FeedbackSource(Protocol):
    def read(self) -> list[Feedback]: ...


class NoFeedback:
    def read(self) -> list[Feedback]:
        return []


class FeedbackFile:
    def __init__(self, path: Path) -> None:
        self.path = path

    def read(self) -> list[Feedback]:
        found: list[Feedback] = []
        for number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip():
                try:
                    found.append(FEEDBACK.validate_json(line))
                except ValidationError as error:
                    raise FeedbackError(f"{self.path} line {number} is not a feedback: {error.errors()[0]['msg']}") from None
        return found


def source_of(path: Path | None) -> FeedbackSource:
    return NoFeedback() if path is None else FeedbackFile(path)


def last_seq(feedback: Iterable[Feedback]) -> int:
    return max((each.seq for each in feedback), default=0)


def moves(feedback: Sequence[Feedback], papers: Iterable[str]) -> dict[str, str]:
    asked = set(papers)
    deciding = [each for each in feedback if each.paper in asked and each.kind == TIER_KIND and each.tier not in (None, UNSURE)]
    latest: dict[str, Feedback] = {}
    for each in sorted(deciding, key=lambda each: (each.created_at, each.seq)):
        latest[each.paper] = each
    return {paper: str(each.tier) for paper, each in latest.items()}


def current_tiers(pipeline: Mapping[str, str], feedback: Sequence[Feedback]) -> dict[str, str]:
    return {**pipeline, **moves(feedback, pipeline)}
