from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.common.errors import AxvError
from axv.pipeline.curate import step as curate
from axv.pipeline.runtime.agents.chunks import CHUNKS
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.runs import Run, jsonl_text, located, read_jsonl, recorded
from axv.pipeline.runtime.status.tables import papers_table
from axv.pipeline.runtime.step import Given, Papers, Step, Taken
from axv.pipeline.tiers import FEATURED_TIER, LABELS
from axv.pipeline.translate import STAGE
from axv.pipeline.translate.translator import TRANSLATIONS
from axv.pipeline.versions import VERSION, recorded_versions
from axv.skills.checking import PAPERS

NAME = STAGE
AGENT_TIMEOUT = 3600
SHOWN = ("id", "title", "translated", "pdf", "reason", "pages")


class TranslateError(AxvError):
    pass


def tiered(origin: Path) -> list[dict[str, Any]]:
    part = Run.of(origin).part(curate.NAME)
    if not (part.result / curate.TIERED).is_file():
        raise TranslateError(f"{part.result} holds no {curate.TIERED}; Translate goes on from a run of axv curate")
    versions = recorded_versions(read_jsonl(part.result / PAPERS), "Curate", origin, "axv curate")
    return [row | {VERSION: versions[row["id"]]} for row in read_jsonl(part.result / curate.TIERED)]


def chosen(given: Given) -> list[dict[str, Any]]:
    if given.origin is None:
        raise TranslateError("Translate goes on from a run whose Curate step judged every paper, and none was found")
    rows = tiered(given.origin)
    if not given.asked.ids:
        return [row for row in rows if row["tier"] == FEATURED_TIER]
    by_id = {row["id"]: row for row in rows}
    if unknown := [paper for paper in given.asked.ids if paper not in by_id]:
        raise TranslateError(f"Curate in {given.origin} gave no tier to {', '.join(unknown)}")
    if lower := [f"{paper} ({LABELS[by_id[paper]['tier']]})" for paper in given.asked.ids if by_id[paper]["tier"] != FEATURED_TIER]:
        raise TranslateError(f"Translate translates Featured papers only, and Curate in {given.origin} put these lower: {', '.join(lower)}")
    return [by_id[paper] for paper in given.asked.ids]


def take(given: Given) -> Taken:
    return Taken([{"id": row["id"], "title": row["title"], VERSION: row[VERSION]} for row in chosen(given)])


def prepare(part: Run, papers: Papers, _chosen: Mapping[str, Any], _given: Given) -> None:
    part.result.mkdir(parents=True)
    for paper in papers:
        (part.work / CHUNKS / paper["id"]).mkdir(parents=True)
    (part.result / PAPERS).write_text(jsonl_text(papers), encoding="utf-8")


def translations(part: Run, papers: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    path = part.result / TRANSLATIONS
    found = {row["id"]: row for row in (read_jsonl(path) if path.is_file() else [])}
    return [found[paper["id"]] for paper in papers if paper["id"] in found]


def statistics(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    translated = sum(row["translated"] for row in rows)
    return {
        "counts": {"judged": len(rows), "translated": translated, "not_translated": len(rows) - translated},
        "papers": [{**{name: row[name] for name in SHOWN}, "cost_usd": row["usage"]["cost_usd"]} for row in rows],
    }


def sum_up(part: Run, rows: Sequence[Mapping[str, Any]], _papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"translations": recorded(part.result / TRANSLATIONS, part.folder), "statistics": statistics(rows)}


def outcomes(part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    papers = read_jsonl(part.result / PAPERS) if (part.result / PAPERS).is_file() else []
    return {
        row["id"]: Outcome(
            NAME,
            "translated" if row["translated"] else "not translated",
            {"judged": "", "why": row["reason"] or str(located(row["pdf"], part.folder)), "note": None},
        )
        for row in translations(part, papers)
    }


def shown(statistics: Mapping[str, Any], folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = [Text(f"{counts['translated']} translated, {counts['not_translated']} not translated")]
    done = [paper for paper in statistics["papers"] if paper["translated"]]
    if done:
        rows = [{**paper, "pdf": f"{counted(paper['pages'], 'page')}, ${paper['cost_usd']:.2f}: {located(paper['pdf'], folder)}"} for paper in done]
        parts.append(papers_table("Translated", rows, "pdf"))
    if failed := [paper for paper in statistics["papers"] if not paper["translated"]]:
        parts.append(papers_table("Not translated", failed, "reason", style="bold yellow"))
    return parts


def ended(counts: Mapping[str, Any], _papers: int) -> str | None:
    return f"{counts['translated']} translated, {counts['not_translated']} not translated" if "translated" in counts else None


STEP = Step(
    name=NAME,
    title="Translate",
    stage=STAGE,
    skills=(),
    sizes=(),
    timeout=AGENT_TIMEOUT,
    model=None,
    source=curate.STEP,
    named_papers_need_source=True,
    expected=(),
    preparing="Writing the papers to translate",
    counts=frozenset(statistics([])["counts"]),
    take=take,
    entering=None,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
)
