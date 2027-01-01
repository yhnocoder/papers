import fcntl
import json
import re
from dataclasses import replace
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from . import glossary
from .config import library_dir
from .day import Day, PublishConflict, image_names
from .feature_progress import report, stopping
from .glossary import GlossaryResult, Review, Snapshot
from .glossary.store import connection
from .notes import ReadingResult
from .papers import Paper, resolve
from .papers.figures import write
from .publishing import PublishReport
from .publishing.magazine import digest


def folder(paper: Paper, root: Path) -> Path:
    return root / "featured" / paper.id[:4] / paper.name


def work_revision(result: ReadingResult) -> str:
    assets = {key: sha256(data).hexdigest() for key, data in result.figures.items()}
    return digest([result.note.model_dump(mode="json"), assets, result.draft, result.reader_report, result.process])


def load_featured(paper: Paper, revision: str, root: Path) -> ReadingResult:
    if not re.fullmatch("[a-f0-9]{64}", revision):
        raise ValueError(f"Invalid Featured revision for {paper.name}")
    result = ReadingResult.load(folder(paper, root) / revision)
    if result.note.paper != paper or result.note.kind != "featured" or work_revision(result) != revision:
        raise ValueError(f"Invalid Featured draft: {paper.name} {revision}")
    return result


def save_featured(result: ReadingResult, *, root: Path | None = None) -> Path:
    note = result.note
    if note.kind != "featured" or image_names(note) != result.figures.keys():
        raise ValueError(f"Invalid Featured note or missing figures: {note.paper.name}")
    base = folder(note.paper, root or library_dir())
    revision = work_revision(result)
    archive = base / revision
    base.mkdir(parents=True, exist_ok=True)
    if not archive.is_dir():
        with TemporaryDirectory(dir=base) as tmp:
            draft = result.export(Path(tmp) / revision)
            try:
                draft.rename(archive)
            except OSError:
                if not archive.is_dir():
                    raise
    if ReadingResult.load(archive) != result:
        raise ValueError(f"Damaged Featured draft: {archive}")
    write(base / "current", revision.encode())
    return archive


def write_featured(paper: Paper, force: bool = False) -> Path:
    from .writing import write_featured_note

    root = library_dir()
    base = folder(paper, root)
    base.mkdir(parents=True, exist_ok=True)
    with (base / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        current = base / "current"
        if current.is_file() and not force:
            revision = current.read_text().strip()
            load_featured(paper, revision, root)
            return base / revision
        return save_featured(write_featured_note(paper, snapshot=glossary.snapshot(), force=force), root=root)


def feature(paper: str | Paper, *, force: bool = False) -> Path:
    from .writing.feature import feature_flow

    return feature_flow(resolve(paper) if isinstance(paper, str) else paper, force=force)


def feature_glossary(reading: list[ReadingResult], snapshot: Snapshot) -> GlossaryResult:
    known = {term.id for term in snapshot.terms} | snapshot.reserved.keys()
    notes = []
    for result in reading:
        note = result.note
        terms = {
            key: ref.model_copy(update={"candidate": None}) if key in known else ref for key, ref in note.terms.items()
        }
        notes.append(note.model_copy(update={"terms": terms}))
    if any(ref.candidate for n in notes for ref in n.terms.values()):
        report("glossary")
        return glossary.collect(notes, snapshot=snapshot)
    return Review().resolve(notes, snapshot)


def selections(day: str, root: Path, *, base: str | None) -> dict[str, str]:
    with connection(root / "library.sqlite") as db:
        reader = db.execute("SELECT 1 FROM sqlite_master WHERE name='feature_selections'").fetchone()
        row = reader and db.execute("SELECT record FROM feature_selections WHERE day=?", (day,)).fetchone()
    record = json.loads(row["record"]) if row else {}
    if set(record.get("batch", [])) - record.get("revisions", {}).keys():
        raise ValueError(f"Featured generation is still in progress for {day}")
    if not record.get("batch"):
        raise ValueError(f"No unpublished Featured drafts for {day}")
    if record.get("baseRevision") != base:
        raise PublishConflict(f"{day} 选稿时的版本和当前 Day 不一致，请先刷新书库并核对选稿。")
    return {f"{key}v{record['versions'][key]}": record["revisions"][key] for key in record["batch"]}


def restore_interested[D: Day](day: D, names: list[str]) -> D:
    missing = set(names)
    if missing - {n.paper.name for n in day.featured}:
        raise ValueError("Can only restore a published Featured paper")
    restored = {}
    figures = day.figures.copy()
    terms = {}
    relations = set()
    removed = {key for note in day.featured if note.paper.name in missing for key in note.terms}
    for version in Day.history(day.date, local=day.base_library):
        if not missing:
            break
        if version.revision == day.base_revision:
            continue
        previous = Day.load_revision(day.date, version.revision, local=day.base_library)
        for note in previous.interested:
            name = note.paper.name
            if name not in missing:
                continue
            restored[name] = note
            missing.remove(name)
            figures.pop(name, None)
            if name in previous.figures:
                figures[name] = previous.figures[name]
            terms.update({t.id: t for t in previous.glossary.terms})
            relations.update(pair for pair in previous.glossary.relations if set(pair) & (note.terms.keys() | removed))
    if missing:
        raise ValueError(f"No previous Interested version for {sorted(missing)}")
    from .day import vocabulary

    notes = [restored.get(note.paper.name, note) for note in day.notes]
    orphaned = removed - {key for note in notes for key in note.terms}
    relations.update(pair for pair in day.glossary.relations if orphaned.isdisjoint(pair))
    terms.update({t.id: t for t in day.glossary.terms})
    result = replace(
        day,
        notes=notes,
        figures=figures,
        glossary=vocabulary(notes, terms.values(), relations, {}, day.glossary.previous),
    )
    result.validate()
    return result


def publish_featured(date: str, drafts: dict[str, str], *, base: str, remove: list[str] | None = None) -> PublishReport:
    root = library_dir()
    day = Day.current(date, local=root)
    if day.base_revision != base:
        raise PublishConflict(f"{date} 已有新版本，请先刷新书库并核对选稿。")
    if not drafts and not remove:
        raise ValueError("Expected a Featured draft or a paper to restore")
    if remove and set(drafts).intersection(remove):
        raise ValueError("Cannot add and remove the same paper")
    updated = day.with_featured(drafts, remove=remove)
    if stopping():
        raise InterruptedError("Publication interrupted")
    report("publishing")
    return updated.publish(local=root)
