from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

from prefect import flow
from prefect.runtime import flow_run
from pydantic import TypeAdapter

from . import catalog, glossary
from .abstract import AbstractRun, abstract
from .briefing import write_briefing
from .day import Day, save_file
from .main_text import MainTextRun, main_text
from .papers import Paper
from .publishing import current_glossary
from .related import related_papers
from .writing import INTERESTED, SKIM, ReadingTaskConfig, reading


def submission_times(papers: list[Paper]) -> dict[str, datetime]:
    if not papers:
        return {}
    with catalog.connect() as db:
        rows = db.execute(
            "SELECT id,version,first_submitted FROM versions WHERE id IN (SELECT unnest(?))",
            [[p.id for p in papers]],
        ).fetchall()
    times = {(pid, v): ts for pid, v, ts in rows}
    return {p.name: times[p.id, p.version] for p in papers}


@flow(persist_result=False, retries=0)
def daily(
    day: date | str,
    *,
    root: Path | str = Path("data/daily"),
    skim: ReadingTaskConfig = SKIM,
    interested: ReadingTaskConfig = INTERESTED,
    force: bool = False,
) -> Day:
    if isinstance(day, str):
        day = date.fromisoformat(day)
    started = datetime.now(UTC)
    folder = Path(root).expanduser().resolve() / day.isoformat() / started.strftime("%Y%m%dT%H%M%S%fZ")
    snapshot = current_glossary()
    a = abstract(day, force=force)
    if not a.results:
        raise ValueError(f"No papers for {day}. Check the local catalog before publishing.")
    save_file(folder / "abstract.json", TypeAdapter(AbstractRun).dump_json(a, indent=2))
    m = main_text(a, force=force)
    save_file(folder / "main-text.json", TypeAdapter(MainTextRun).dump_json(m, indent=2))
    if m.missing:
        raise ValueError(f"Missing full text for {day}: {m.missing}")
    related = related_papers(a, m)
    written = reading(m, skim=skim, interested=interested, snapshot=snapshot, force=force)
    selected = {r.paper.paper.name: r.judgment.tier for r in m if r.judgment.tier in ("interested", "skim")}
    if written.missing or {n.paper.name: n.kind for n in written.notes} != selected:
        raise ValueError(f"Incomplete reading results for {day}: {written.missing}")
    for result in written:
        replace(result, figures={}).export(folder / "archive" / result.note.paper.name)
    submitted = submission_times([n.paper for n in [*written.notes, *related]])
    with ThreadPoolExecutor(max_workers=1) as pool:
        briefing = pool.submit(copy_context().run, write_briefing, written.notes, force=force)
        terms = glossary.collect(written.notes, snapshot=snapshot, force=force)
    edition = Day.assemble(day, written.results, related, briefing.result(), snapshot, terms, submitted)
    edition.created = started
    edition.flows = {
        "daily": str(flow_run.id),
        "abstract": str(a.id),
        "main_text": str(m.id),
        "reading": str(written.id),
    }
    edition.save(folder)
    return edition
