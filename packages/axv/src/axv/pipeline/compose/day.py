from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.common.errors import AxvError
from axv.pipeline.curate import step as curate
from axv.pipeline.reading import step as reading
from axv.pipeline.recall import abstract, main_text
from axv.pipeline.runtime.runs import RESULTS, RUN, Run, located, read_json, read_jsonl
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import INTERESTED, OUT, RELATED
from axv.pipeline.translate import step as translate
from axv.pipeline.translate.translator import PDF, TRANSLATIONS
from axv.pipeline.versions import recorded_versions
from axv.skills.checking import PAPERS
from axv.skills.reading.note import NOTE

IN_SCOPE = (INTERESTED, RELATED)
CURATED_BY = (curate.REVIEW, curate.PICK)


class DayError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Noted:
    paper: str
    tier: str
    run: str
    folder: Path
    terms: Sequence[Mapping[str, str]]

    @property
    def path(self) -> Path:
        return self.folder / NOTE


@dataclass(frozen=True, slots=True)
class Translated:
    paper: str
    run: str
    version: int
    translated: bool
    reason: str | None
    pdf: Path | None


@dataclass(frozen=True, slots=True)
class Day:
    date: str
    papers: Sequence[Mapping[str, Any]]
    versions: Mapping[str, int]
    abstract: Mapping[str, Mapping[str, Any]]
    main_text: Mapping[str, Mapping[str, Any]]
    curate: Mapping[str, Mapping[str, Any]]
    notes: Mapping[tuple[str, str], Noted]
    translations: Mapping[str, Translated]
    sources: Mapping[str, list[str]]

    def pipeline_tier(self, paper: str) -> str:
        if paper in self.curate:
            return self.curate[paper]["tier"]
        if paper in self.main_text:
            return self.main_text[paper]["tier"]
        if abstract.enters_main_text(self.abstract[paper]):
            raise DayError(f"{paper} was let through by Abstract but Main text has no judgment of it, so it has no tier")
        return OUT

    def in_scope(self, paper: str) -> bool:
        return paper in self.main_text and self.main_text[paper]["tier"] in IN_SCOPE


def went_on_from(run: Path) -> Path:
    named = read_json(run / RUN).get("from")
    if not named:
        raise DayError(f"{run} does not name the run it went on from")
    return located(named, Run.of(run).folder)


def run_holding(run: Path, step: str) -> Path:
    for each in (run, went_on_from(run)):
        if (each / step / JUDGMENTS).is_file():
            return each
    raise DayError(f"neither {run} nor the run it went on from holds the judgments of {step}")


def run_name(run: Path, date: str) -> str:
    return run.name if run.parent.name == f"date-{date}" else f"{run.parent.name}/{run.name}"


def date_runs(folder: Path, stage: str, date: str) -> list[Path]:
    runs = folder / stage / RESULTS / f"date-{date}"
    return sorted(each for each in runs.iterdir() if (each / RUN).is_file()) if runs.is_dir() else []


def curated(origin: Path) -> dict[str, dict[str, Any]]:
    part = Run.of(origin).part(curate.NAME)
    read = {row["id"]: row["read_main_text"] for row in read_jsonl(part.result / JUDGMENTS) if "read_main_text" in row}
    tiers = read_jsonl(part.result / curate.TIERED)
    return {
        row["id"]: {"tier": row["tier"], "why": row["why"], "read_main_text": read.get(row["id"], True)} for row in tiers if row["decided_by"] in CURATED_BY
    }


def latest_notes(folder: Path, date: str) -> tuple[dict[tuple[str, str], Noted], list[str]]:
    notes: dict[tuple[str, str], Noted] = {}
    for run in date_runs(folder, reading.STAGE, date):
        part = run / reading.NAME
        if (part / reading.NOTES_FILE).is_file():
            for row in read_jsonl(part / reading.NOTES_FILE):
                notes[row["id"], row["tier"]] = Noted(row["id"], row["tier"], run.name, part / reading.NOTES / row["id"], row["terms"])
    return notes, sorted({note.run for note in notes.values()})


def latest_translations(folder: Path, date: str) -> tuple[dict[str, Translated], list[str]]:
    found: dict[str, Translated] = {}
    for run in date_runs(folder, translate.STAGE, date):
        part = run / translate.NAME
        if (part / TRANSLATIONS).is_file():
            for row in read_jsonl(part / TRANSLATIONS):
                pdf = part / PDF / Path(row["pdf"]).name if row["pdf"] else None
                found[row["id"]] = Translated(row["id"], run.name, row["version"], row["translated"], row["reason"], pdf)
    return found, sorted({each.run for each in found.values()})


def day_of(origin: Path, date: str) -> Day:
    reached = run_holding(went_on_from(origin), main_text.NAME)
    screened = run_holding(reached, abstract.NAME)
    papers = read_jsonl(screened / abstract.NAME / PAPERS)
    judged = {row["id"]: row for row in read_jsonl(screened / abstract.NAME / JUDGMENTS)}
    if unjudged := [paper["id"] for paper in papers if paper["id"] not in judged]:
        raise DayError(f"Abstract in {screened} has no judgment of {', '.join(unjudged)}")
    screened_versions = recorded_versions(papers, "Abstract", screened, "axv recall run")
    read_versions = recorded_versions(read_jsonl(reached / main_text.NAME / PAPERS), "Main text", reached, "axv recall main-text")
    folder = Run.of(origin).result.parents[3]
    notes, noting = latest_notes(folder, date)
    translations, translating = latest_translations(folder, date)
    recall_runs = [run_name(run, date) for run in dict.fromkeys((screened, reached))]
    return Day(
        date=date,
        papers=sorted(papers, key=lambda paper: paper["id"]),
        versions={paper["id"]: read_versions.get(paper["id"], screened_versions[paper["id"]]) for paper in papers},
        abstract=judged,
        main_text={row["id"]: row for row in read_jsonl(reached / main_text.NAME / JUDGMENTS)},
        curate=curated(origin),
        notes=notes,
        translations=translations,
        sources={"recall": recall_runs, "curate": [run_name(origin, date)], "reading": noting, "translate": translating},
    )
