from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.common.errors import AxvError
from axv.pipeline.curate import step as curate
from axv.pipeline.reading import step as reading
from axv.pipeline.recall import abstract, main_text
from axv.pipeline.runtime.runs import RESULTS, RUN, Run, read_jsonl
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import INTERESTED, OUT, RELATED, SKIM
from axv.pipeline.translate import step as translate
from axv.pipeline.translate.translator import PDF, TRANSLATIONS, pdf_name
from axv.pipeline.versions import recorded_versions
from axv.skills.checking import PAPERS
from axv.skills.reading.note import NOTE

IN_SCOPE = (INTERESTED, SKIM, RELATED)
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
    elsewhere: Callable[[Translated], bool] = lambda _translated: False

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


def notes_of(run: Path | None) -> dict[tuple[str, str], Noted]:
    if run is None or not (part := run / reading.NAME / reading.NOTES_FILE).is_file():
        return {}
    part = part.parent
    rows = read_jsonl(part / reading.NOTES_FILE)
    return {(row["id"], row["tier"]): Noted(row["id"], row["tier"], run.name, part / reading.NOTES / row["id"], row["terms"]) for row in rows}


def translations_of(run: Path | None) -> dict[str, Translated]:
    if run is None or not (part := run / translate.NAME / TRANSLATIONS).is_file():
        return {}
    part = part.parent
    rows = read_jsonl(part / TRANSLATIONS)
    return {
        row["id"]: Translated(row["id"], run.name, row["version"], row["translated"], row["reason"], part / PDF / pdf_name(row) if row["translated"] else None)
        for row in rows
    }


@dataclass(frozen=True, slots=True)
class DayRuns:
    abstract: Path
    main_text: Path
    curate: Path
    reading: Path | None = None
    translate: Path | None = None

    def named(self) -> dict[str, Path | None]:
        return {
            abstract.NAME: self.abstract,
            main_text.NAME: self.main_text,
            curate.NAME: self.curate,
            reading.NAME: self.reading,
            translate.NAME: self.translate,
        }


def day_of(date: str, runs: DayRuns) -> Day:
    screened, reached, origin = runs.abstract, runs.main_text, runs.curate
    papers = read_jsonl(screened / abstract.NAME / PAPERS)
    judged = {row["id"]: row for row in read_jsonl(screened / abstract.NAME / JUDGMENTS)}
    if unjudged := [paper["id"] for paper in papers if paper["id"] not in judged]:
        raise DayError(f"Abstract in {screened} has no judgment of {', '.join(unjudged)}")
    screened_versions = recorded_versions(papers, "Abstract", screened, "axv recall")
    read_versions = recorded_versions(read_jsonl(reached / main_text.NAME / PAPERS), "Main text", reached, "axv recall --step main-text")
    notes, translations = notes_of(runs.reading), translations_of(runs.translate)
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
        sources={
            "recall": recall_runs,
            "curate": [run_name(origin, date)],
            "reading": [] if runs.reading is None else [run_name(runs.reading, date)],
            "translate": [] if runs.translate is None else [run_name(runs.translate, date)],
        },
    )
