from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.catalog.lookup import catalog_papers
from axv.common.buckets import Remote
from axv.common.errors import AxvError
from axv.common.uploads import Action, Context, Uploads, refreshed
from axv.pipeline.curate import step as curate
from axv.pipeline.runtime.agents.chunks import CHUNKS
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.results import carried_folders, rows_carried
from axv.pipeline.runtime.runs import Run, jsonl_text, located, read_jsonl, recorded
from axv.pipeline.runtime.status.tables import papers_table
from axv.pipeline.runtime.step import Given, Papers, Step, Taken
from axv.pipeline.tiers import FEATURED_TIER, LABELS
from axv.pipeline.translate import STAGE
from axv.pipeline.translate.translator import PDF, TRANSLATIONS, pdf_name
from axv.pipeline.versions import VERSION, recorded_versions
from axv.skills.checking import PAPERS

NAME = STAGE
AGENT_TIMEOUT = 3600
PAPERS_FOLDER = "papers"
SHOWN = ("id", "title", "translated", "reason", "pages")


class TranslateError(AxvError):
    pass


def tiered(origin: Path) -> list[dict[str, Any]]:
    part = Run.of(origin).part(curate.NAME)
    if not (part.result / curate.TIERED).is_file():
        raise TranslateError(f"{part.result} holds no {curate.TIERED}; Translate goes on from a run of axv curate")
    versions = recorded_versions(read_jsonl(part.result / PAPERS), "Curate", origin, "axv curate")
    return [row | {VERSION: versions[row["id"]]} for row in read_jsonl(part.result / curate.TIERED)]


def take(given: Given) -> Taken:
    asked = given.asked
    if asked.day is None:
        found = catalog_papers(asked.ids, given.config, given.environment)
        return Taken([{"id": paper, "title": found[paper]["title"], VERSION: found[paper][VERSION]} for paper in asked.ids])
    origin = given.upstream(curate.STEP)
    rows = [{"id": row["id"], "title": row["title"], VERSION: row[VERSION], "tier": row["tier"]} for row in tiered(origin)]
    taken_from = {curate.NAME: origin}
    if not asked.ids:
        return Taken([row for row in rows if row["tier"] == FEATURED_TIER], taken_from=taken_from)
    by_id = {row["id"]: row for row in rows}
    named = f"Curate of {asked.day.isoformat()} ({Run.of(origin).full_name})"
    if unknown := [paper for paper in asked.ids if paper not in by_id]:
        raise TranslateError(f"{named} gave no tier to {', '.join(unknown)}")
    if lower := [f"{paper} ({LABELS[by_id[paper]['tier']]})" for paper in asked.ids if by_id[paper]["tier"] != FEATURED_TIER]:
        raise TranslateError(f"Translate translates Featured papers only, and {named} put these lower: {', '.join(lower)}")
    return Taken([by_id[paper] for paper in asked.ids], taken_from=taken_from)


def prepare(part: Run, papers: Papers, _chosen: Mapping[str, Any], _given: Given) -> None:
    part.result.mkdir(parents=True)
    for paper in papers:
        (part.work / CHUNKS / paper["id"]).mkdir(parents=True)
    (part.result / PAPERS).write_text(jsonl_text({"id": paper["id"], "title": paper["title"], VERSION: paper[VERSION]} for paper in papers), encoding="utf-8")


def translations(part: Run, papers: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    path = part.result / TRANSLATIONS
    found = {row["id"]: row for row in (read_jsonl(path) if path.is_file() else [])}
    return [found[paper["id"]] for paper in papers if paper["id"] in found]


def pdf_of(part: Run, row: Mapping[str, Any]) -> Path | None:
    return part.result / PDF / pdf_name(row) if row["translated"] else None


def statistics(rows: Sequence[Mapping[str, Any]], part: Run | None = None) -> dict[str, Any]:
    translated = sum(row["translated"] for row in rows)

    def pdf(row: Mapping[str, Any]) -> str | None:
        kept = None if part is None else pdf_of(part, row)
        return None if kept is None or part is None else recorded(kept, part.folder)

    return {
        "counts": {"judged": len(rows), "translated": translated, "not_translated": len(rows) - translated},
        "papers": [{**{name: row[name] for name in SHOWN}, "pdf": pdf(row), "cost_usd": row["usage"]["cost_usd"]} for row in rows],
    }


def sum_up(part: Run, rows: Sequence[Mapping[str, Any]], _papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"translations": recorded(part.result / TRANSLATIONS, part.folder), "statistics": statistics(rows, part)}


def carry(part: Run, base: Run, redone: Sequence[str]) -> None:
    rows_carried(PAPERS, TRANSLATIONS)(part, base, redone)
    carried_folders(part.result / PDF, base.result / PDF, lambda name: name.partition("v")[0] not in redone)


def pdf_key(row: Mapping[str, Any]) -> str:
    return f"{PAPERS_FOLDER}/{row['id']}v{row[VERSION]}/{pdf_name(row)}"


def uploads(result: Path, remote: Remote, _context: Context) -> Uploads:
    part = Run.of(result).part(NAME)
    bucket = remote.translations
    actions: list[Action] = []
    for row in read_jsonl(part.result / TRANSLATIONS) if (part.result / TRANSLATIONS).is_file() else []:
        kept = pdf_of(part, row)
        if kept is not None and kept.is_file():
            key = pdf_key(row)
            actions += refreshed(bucket, key, kept.read_bytes(), bucket.keys(key))
    return Uploads(before=actions)


def outcomes(part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    papers = read_jsonl(part.result / PAPERS) if (part.result / PAPERS).is_file() else []
    return {
        row["id"]: Outcome(
            NAME,
            "translated" if row["translated"] else "not translated",
            {"judged": "", "why": row["reason"] or str(pdf_of(part, row)), "note": None},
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
    results=(PAPERS, TRANSLATIONS),
    cleared={TRANSLATIONS: ("pdf", "workdir")},
    judged=TRANSLATIONS,
    carry=carry,
    uploads=uploads,
)
