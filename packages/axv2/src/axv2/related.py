from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, ConfigDict

from .papers import Paper

if TYPE_CHECKING:
    from .abstract import AbstractResult
    from .main_text import MainTextResult


class RelatedPaper(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    paper: Paper
    title: str
    summary: str
    stage: Literal["abstract", "main_text"]


def related_papers(abstract: Iterable["AbstractResult"], main_text: Iterable["MainTextResult"]) -> list[RelatedPaper]:
    from .catalog import lookup

    reviewed = {r.paper.id: r for r in main_text}
    short = [r for r in abstract if r.judgment.interest == "related" and r.paper.id not in reviewed]
    records = lookup([r.paper for r in short])
    items = [
        RelatedPaper(paper=r.paper, title=record.title, summary=r.judgment.summary, stage="abstract")
        for r, record in zip(short, records, strict=True)
    ]
    items.extend(
        RelatedPaper(paper=r.paper.paper, title=r.paper.title, summary=r.judgment.summary, stage="main_text")
        for r in reviewed.values()
        if r.judgment.tier == "related"
    )
    return sorted(items, key=lambda item: item.paper.id)
