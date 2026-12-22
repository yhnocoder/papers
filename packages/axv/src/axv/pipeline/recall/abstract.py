import hashlib
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.batch import BatchError, batch_papers
from axv.catalog.lookup import catalog_files, catalog_papers
from axv.common.errors import AxvError
from axv.pipeline.recall import STAGE
from axv.pipeline.runtime.agents.chunks import chunk_folders, write_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.results import rows_carried
from axv.pipeline.runtime.runs import Run, jsonl_text, read_jsonl
from axv.pipeline.runtime.status.tables import counts_table, papers_table
from axv.pipeline.runtime.step import Given, Papers, Size, Skill, Step, Taken
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.versions import VERSION
from axv.skills.checking import PAPERS

NAME = "abstract"
ENTERS = "in"
STAYS_OUT = "out"
RELATED = "related"
FIELDS = ("id", "title", "authors", "cats", "comments", "abstract")
PAGES = "pages"
ENTERS_MAIN_TEXT = ("beyond", "cannot_judge")
INTERESTS = ("beyond", "related", "cannot_judge", "no")
LABELS = {"beyond": "beyond related", "related": "related", "cannot_judge": "cannot judge", "no": "no"}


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
    try:
        chosen = batch_papers(files, asked.day)
    except BatchError as error:
        raise AbstractError(f"{error} (the catalog in {catalog})") from None
    if not asked.ids:
        return Taken(in_judging_order(chosen.papers, asked.day), chosen.withdrawn)
    held = {paper["id"]: paper for paper in chosen.papers}
    left_out = {paper["id"] for paper in chosen.withdrawn}
    if strangers := [paper for paper in asked.ids if paper not in held]:
        why = "; ".join(f"{paper} was withdrawn" if paper in left_out else f"{paper} is not among its new papers" for paper in strangers)
        raise AbstractError(f"the batch of {asked.day.isoformat()} does not hold every paper named: {why}")
    return Taken(in_judging_order([held[paper] for paper in asked.ids], asked.day))


def in_judging_order(papers: Sequence[Mapping[str, Any]], day: date) -> Papers:
    return sorted((dict(paper) for paper in papers), key=lambda paper: hashlib.md5((paper["id"] + day.isoformat()).encode()).hexdigest())  # noqa: S324


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], _given: Given) -> None:
    rows = [{name: paper.get(name) for name in FIELDS} for paper in papers]
    groups = [rows[start : start + chosen["chunk_size"]] for start in range(0, len(rows), chosen["chunk_size"])]

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text(group), encoding="utf-8")
        write_pages(folder / PAGES, group, chosen["page_size"])

    write_chunks(part, NAME, [row | {VERSION: paper[VERSION]} for row, paper in zip(rows, papers, strict=True)], groups, write)


def digests(part: Run) -> dict[str, dict[str, str]]:
    return {
        paper["id"]: {"abstract_sha256": hashlib.sha256(paper_text(paper).encode()).hexdigest()}
        for chunk in chunk_folders(part)
        for paper in read_jsonl(chunk / PAPERS)
    }


def enters_main_text(row: Mapping[str, Any]) -> bool:
    return row["interest"] in ENTERS_MAIN_TEXT


def statistics(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> dict[str, Any]:
    interests = Counter(row["interest"] for row in judgments)
    entering = sum(interests[interest] for interest in ENTERS_MAIN_TEXT)

    def by_reason(interest: str) -> dict[str, int]:
        return dict(Counter(row["reason"] for row in judgments if row["interest"] == interest).most_common())

    def by_direction(interest: str) -> dict[str, int]:
        return dict(Counter(direction for row in judgments if row["interest"] == interest for direction in row["directions"]).most_common())

    return {
        "counts": {
            "judged": len(judgments),
            "by_interest": {interest: interests[interest] for interest in INTERESTS},
            "enters_main_text": entering,
            "enters_main_text_rate": round(entering / len(judgments), 3) if judgments else None,
            "beyond_by_direction": by_direction("beyond"),
            "related_by_direction": by_direction("related"),
            "related_by_reason": by_reason("related"),
            "no_by_reason": by_reason("no"),
        },
        "cannot_judge": listed([row for row in judgments if row["interest"] == "cannot_judge"], titles),
        "related_for_other_reasons": listed([row for row in judgments if row["interest"] == RELATED and row["reason"] == "other"], titles),
    }


def listed(rows: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> list[dict[str, Any]]:
    return [{"id": row["id"], "title": titles.get(row["id"], ""), "reason": row["reason"], "why": row["why"]} for row in rows]


def sum_up(_part: Run, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"statistics": statistics(judgments, {paper["id"]: paper["title"] for paper in papers})}


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    judged = " · ".join([LABELS[row["interest"]], *filter(None, [row["reason"]]), *row["directions"]])
    return {"judged": judged, "why": row["why"], "note": None}


def outcomes(part: Run, last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    path = part.result / JUDGMENTS
    found: dict[str, Outcome] = {}
    for row in read_jsonl(path) if path.is_file() else []:
        entered = enters_main_text(row)
        if entered and not last:
            continue
        found[row["id"]] = Outcome(NAME, ENTERS if entered else RELATED if row["interest"] == RELATED else STAYS_OUT, verdict(row))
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
        for title, key in (
            ("Beyond Related, by direction", "beyond_by_direction"),
            ("Related, by direction", "related_by_direction"),
            ("Related, by reason", "related_by_reason"),
            ("No, by reason", "no_by_reason"),
        )
        if counts[key]
    ]
    if statistics["cannot_judge"]:
        parts.append(papers_table("Cannot judge", statistics["cannot_judge"], "reason"))
    if statistics["related_for_other_reasons"]:
        parts.append(papers_table("Related for other reasons", statistics["related_for_other_reasons"], "why"))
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
    expected=(ENTERS, RELATED, STAYS_OUT),
    preparing="Writing the chunks",
    counts=frozenset(statistics([], {})["counts"]),
    carry=rows_carried(PAPERS, JUDGMENTS),
    take=take,
    entering=None,
    digests=digests,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
)
