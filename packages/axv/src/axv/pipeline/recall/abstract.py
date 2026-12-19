import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.batch import batch_papers
from axv.catalog.lookup import catalog_files, catalog_papers
from axv.common.errors import AxvError
from axv.pipeline.recall import STAGE
from axv.pipeline.runtime.agents.chunks import write_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.runs import Run, jsonl_text, read_jsonl
from axv.pipeline.runtime.status.tables import counts_table, papers_table
from axv.pipeline.runtime.step import Given, Papers, Size, Skill, Step, Taken
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.versions import VERSION
from axv.skills.checking import PAPERS

NAME = "abstract"
ENTERS = "in"
STAYS_OUT = "out"
FIELDS = ("id", "title", "authors", "cats", "comments", "abstract")
PAGES = "pages"
ENTERS_MAIN_TEXT = ("want", "unsure", "cannot_judge")
INTERESTS = ("want", "unsure", "cannot_judge", "no")
LABELS = {"want": "want", "unsure": "unsure", "cannot_judge": "cannot judge", "no": "no"}


class AbstractError(AxvError):
    pass


def paper_text(paper: Mapping[str, Any]) -> str:
    details = [
        f"作者：{paper['authors']}" if paper.get("authors") else None,
        f"分类：{', '.join(paper['cats'])}" if paper.get("cats") else None,
        f"comment：{paper['comments']}" if paper.get("comments") else None,
    ]
    return "\n\n".join([f"## {paper['id']}", f"**{paper['title']}**", *filter(None, details), paper["abstract"]])


def write_pages(folder: Path, papers: Sequence[Mapping[str, Any]], size: int) -> None:
    folder.mkdir()
    for number, start in enumerate(range(0, len(papers), size), 1):
        (folder / f"{number:02d}.md").write_text("\n\n".join(paper_text(paper) for paper in papers[start : start + size]) + "\n", encoding="utf-8")


def take(given: Given) -> Taken:
    asked = given.asked
    if asked.day is None:
        found = catalog_papers(asked.ids, given.config, given.environment)
        return Taken([found[paper] for paper in asked.ids])
    catalog, files = catalog_files(given.config, given.environment)
    chosen = batch_papers(files, asked.day)
    if not chosen.papers:
        raise AbstractError(f"the catalog in {catalog} holds no paper of the batch of {asked.day.isoformat()}; bring it up to date with axv catalog pull")
    return Taken(in_judging_order(chosen.papers, asked.day), chosen.withdrawn)


def in_judging_order(papers: Sequence[Mapping[str, Any]], day: date) -> Papers:
    return sorted((dict(paper) for paper in papers), key=lambda paper: hashlib.md5((paper["id"] + day.isoformat()).encode()).hexdigest())  # noqa: S324


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], _given: Given) -> None:
    rows = [{name: paper.get(name) for name in FIELDS} for paper in papers]
    groups = [rows[start : start + chosen["chunk_size"]] for start in range(0, len(rows), chosen["chunk_size"])]

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text(group), encoding="utf-8")
        write_pages(folder / PAGES, group, chosen["page_size"])

    write_chunks(part, NAME, [row | {VERSION: paper[VERSION]} for row, paper in zip(rows, papers, strict=True)], groups, write)


def enters_main_text(row: Mapping[str, Any]) -> bool:
    return row["interest"] in ENTERS_MAIN_TEXT


def statistics(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> dict[str, Any]:
    interests = Counter(row["interest"] for row in judgments)
    entering = sum(interests[interest] for interest in ENTERS_MAIN_TEXT)

    def by_reason(interest: str) -> dict[str, int]:
        return dict(Counter(row["reason"] for row in judgments if row["interest"] == interest).most_common())

    return {
        "counts": {
            "judged": len(judgments),
            "by_interest": {interest: interests[interest] for interest in INTERESTS},
            "enters_main_text": entering,
            "enters_main_text_rate": round(entering / len(judgments), 3) if judgments else None,
            "want_by_direction": dict(Counter(direction for row in judgments if row["interest"] == "want" for direction in row["directions"]).most_common()),
            "unsure_by_reason": by_reason("unsure"),
            "no_by_reason": by_reason("no"),
        },
        "cannot_judge": [
            {"id": row["id"], "title": titles.get(row["id"], ""), "reason": row["reason"], "why": row["why"]}
            for row in judgments
            if row["interest"] == "cannot_judge"
        ],
    }


def sum_up(_part: Run, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"statistics": statistics(judgments, {paper["id"]: paper["title"] for paper in papers})}


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    judged = " · ".join([LABELS[row["interest"]], *filter(None, [row["reason"]]), *row["directions"]])
    return {"judged": judged, "why": row["why"], "note": row["question"]}


def outcomes(part: Run, last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    path = part.result / JUDGMENTS
    found: dict[str, Outcome] = {}
    for row in read_jsonl(path) if path.is_file() else []:
        entered = enters_main_text(row)
        if entered and not last:
            continue
        found[row["id"]] = Outcome(NAME, ENTERS if entered else STAYS_OUT, verdict(row))
    return found


def shown(statistics: Mapping[str, Any], _folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    judged = counts["judged"]
    if not judged:
        return []
    parts: list[RenderableType] = [
        Text.assemble("Enters Main text: ", (f"{counts['enters_main_text']} of {judged}", "bold"), f" ({counts['enters_main_text_rate']:.0%})"),
        counts_table("Judgments", {LABELS[interest]: counts["by_interest"][interest] for interest in INTERESTS}),
    ]
    parts += [
        counts_table(title, counts[key])
        for title, key in (("Want, by direction", "want_by_direction"), ("Unsure, by reason", "unsure_by_reason"), ("No, by reason", "no_by_reason"))
        if counts[key]
    ]
    if statistics["cannot_judge"]:
        parts.append(papers_table("Cannot judge", statistics["cannot_judge"], "reason"))
    return parts


def ended(counts: Mapping[str, Any], papers: int) -> str | None:
    return f"{counts['enters_main_text']} of {papers} enter Main text" if "enters_main_text" in counts else None


STEP = Step(
    name=NAME,
    title="Abstract",
    stage=STAGE,
    skills=(Skill(NAME, "instructions", "how the Abstract step judges"),),
    sizes=(Size("chunk_size", 100, "the most papers one agent judges"), Size("page_size", 20)),
    timeout=900,
    model="sonnet",
    source=None,
    named_papers_need_source=False,
    expected=(ENTERS, STAYS_OUT),
    preparing="Writing the chunks",
    counts=frozenset(statistics([], {})["counts"]),
    take=take,
    entering=None,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
)
