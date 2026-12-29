from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from datetime import date as Date
from pathlib import Path
from typing import TYPE_CHECKING, Self

from pydantic import AwareDatetime, BaseModel, Field, TypeAdapter

from .config import library_dir
from .glossary import Definition, GlossaryResult, Mention, Snapshot, Term
from .notes import IMAGE, Briefing, Note, ReadingResult
from .papers import Paper, paper_names
from .papers.figures import image_path, valid_image, write
from .related import RelatedPaper

if TYPE_CHECKING:
    from .publishing import PublishReport


class Byline(BaseModel):
    authors: str
    directions: list[str]


class Run(BaseModel):
    day: Date
    created: AwareDatetime
    submitted: dict[str, AwareDatetime]
    notes: list[Paper]
    flows: dict[str, str]
    bylines: dict[str, Byline] = Field(default_factory=dict)


class DayGlossary(BaseModel):
    previous: dict[str, Definition] = Field(default_factory=dict)
    terms: tuple[Term, ...]
    relations: tuple[tuple[str, str], ...] = ()


RELATED = TypeAdapter(list[RelatedPaper])


def image_names(note: Note) -> set[str]:
    matches = IMAGE.findall(note.body)
    if len(matches) != note.body.count("!["):
        raise ValueError(f"Invalid image in {note.paper.name}")
    names = set()
    for caption, src, _ in matches:
        path = Path(src)
        if not caption.strip() or not src.startswith("figures/") or ".." in path.parts or src != path.as_posix():
            raise ValueError(f"Invalid image link: {src}")
        names.add(src.removeprefix("figures/"))
    return names


def resolve_notes(notes: list[Note], result: GlossaryResult) -> list[Note]:
    if set(result.bodies) != {n.paper.name for n in notes}:
        raise ValueError("Glossary and Reading must cover the same paper versions")
    refs: dict[str, dict[str, Mention]] = defaultdict(dict)
    for ref in result.paper_terms:
        if ref.paper.name not in result.bodies or ref.term_id in refs[ref.paper.name]:
            raise ValueError(f"Unexpected reference: {ref}")
        refs[ref.paper.name][ref.term_id] = Mention(context=ref.context)
    return [
        n.model_copy(update={"body": result.bodies[n.paper.name], "terms": refs[n.paper.name], "summary": None})
        for n in notes
    ]


def vocabulary(
    notes: list[Note],
    definitions: Iterable[Term],
    relations: Iterable[tuple[str, str]],
    updates: dict[str, Definition],
    previous: dict[str, Definition] | None = None,
) -> DayGlossary:
    used = {key for note in notes for key in note.terms}
    before = {key: value for key, value in (previous or {}).items() if key in used}
    edges = {(a, b) for a, b in relations if a in used or b in used}
    used.update(key for edge in edges for key in edge)
    known = {term.id: term for term in definitions if term.id in used}
    for key, update in updates.items():
        term = known[key]
        before[key] = Definition.model_validate(term.model_dump(exclude={"id", "related_to"}))
        known[key] = term.model_copy(update=update.model_dump())
    terms = tuple(known[k] for k in sorted(known))
    for term in terms:
        for other in term.related_to:
            if other in used and term.id < other:
                edges.add((term.id, other))
    retained = tuple(t.model_copy(update={"related_to": ()}) for t in terms)
    return DayGlossary(terms=retained, relations=tuple(sorted(edges)), previous=before)


@dataclass
class Day:
    date: Date
    notes: list[Note]
    related: list[RelatedPaper]
    briefing: Briefing
    glossary: DayGlossary
    submitted: dict[str, datetime]
    figures: dict[str, dict[str, bytes]] = field(default_factory=dict, repr=False)
    created: datetime = field(default_factory=lambda: datetime.now(UTC))
    flows: dict[str, str] = field(default_factory=dict)
    path: Path | None = None
    bylines: dict[str, Byline] = field(default_factory=dict)

    @classmethod
    def assemble(
        cls,
        day: Date,
        reading: list[ReadingResult],
        related: list[RelatedPaper],
        briefing: Briefing,
        snapshot: Snapshot,
        glossary: GlossaryResult,
        submitted: dict[str, datetime],
    ) -> Self:
        notes = resolve_notes([r.note for r in reading], glossary)
        figures = {r.note.paper.name: r.figures for r in reading if r.figures}
        terms = vocabulary(notes, (*snapshot.terms, *glossary.new_terms), glossary.relations, glossary.updates)
        result = cls(day, notes, related, briefing, terms, submitted, figures)
        result.validate()
        return result

    @property
    def featured(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "featured"]

    def with_featured(self, selections: dict[str, str] | None = None) -> Self:
        from . import featured, glossary
        from .publishing.magazine import load_version

        if selections is None:
            selections = featured.selections(self.date.isoformat())
        current = glossary.snapshot()

        available = {n.paper.name: n for n in self.interested + self.featured}
        if missing := selections.keys() - available.keys():
            raise ValueError(f"Not in Interested or Featured: {sorted(missing)}")
        notes = [n for n in self.notes if n.paper.name not in selections]
        figures = self.figures.copy()
        definitions = {t.id: t for t in self.glossary.terms}
        for name, revision in selections.items():
            note, files = load_version(available[name].paper, revision, "featured")
            if note.terms.keys() != note.mentions(note.body).keys():
                raise ValueError(f"Unresolved references in {name}. Run feature-glossary before publishing.")
            notes.append(note)
            figures.pop(name, None)
            if files:
                figures[name] = files
        definitions.update({t.id: t for t in current.terms})
        terms = vocabulary(notes, definitions.values(), self.glossary.relations, {}, self.glossary.previous)
        edition = replace(self, notes=notes, figures=figures, glossary=terms, path=None, created=datetime.now(UTC))
        edition.validate()
        return edition

    @property
    def interested(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "interested"]

    @property
    def skim(self) -> list[Note]:
        return [n for n in self.notes if n.kind == "skim"]

    def replace_note(
        self, reading: ReadingResult, glossary: GlossaryResult, *, snapshot: Snapshot | None = None
    ) -> None:
        name = reading.note.paper.name
        index = next((i for i, n in enumerate(self.notes) if n.paper.name == name), None)
        if index is None or self.notes[index].kind != reading.note.kind:
            raise ValueError(f"Expected an existing {reading.note.kind} note for {name}")
        notes = self.notes.copy()
        (notes[index],) = resolve_notes([reading.note], glossary)
        figures = self.figures.copy()
        if reading.figures:
            figures[name] = reading.figures
        else:
            figures.pop(name, None)
        known = snapshot.terms if snapshot else ()
        source = {term.id: term for term in (*self.glossary.terms, *glossary.new_terms)}
        for term in known:
            if term.id not in self.glossary.previous or term.id in glossary.updates:
                source[term.id] = term
        terms = vocabulary(
            notes,
            source.values(),
            (*self.glossary.relations, *glossary.relations),
            glossary.updates,
            self.glossary.previous,
        )
        replace(self, notes=notes, figures=figures, glossary=terms).validate()
        self.notes, self.figures, self.glossary = notes, figures, terms

    def validate(self) -> None:
        names = paper_names([n.paper for n in [*self.notes, *self.related]])
        if set(names) != self.submitted.keys() or any(t.utcoffset() is None for t in self.submitted.values()):
            raise ValueError("Expected a submission time for each paper version")
        if self.bylines and self.bylines.keys() != self.submitted.keys():
            raise ValueError("Expected authors and directions for each paper version")
        known = {t.id for t in self.glossary.terms}
        if set(self.glossary.previous) - {key for note in self.notes for key in note.terms}:
            raise ValueError("Cannot revise a term unused by the notes")
        if len(known) != len(self.glossary.terms) or any(a == b or {a, b} - known for a, b in self.glossary.relations):
            raise ValueError("Inconsistent glossary")
        for note in self.notes:
            name = note.paper.name
            if not note.body.strip() or not note.original_title.strip():
                raise ValueError(f"Empty note or title: {name}")
            if (
                any(m.candidate for m in note.terms.values())
                or note.mentions(note.body).keys() != note.terms.keys()
                or note.terms.keys() - known
            ):
                raise ValueError(f"Unresolved terms in {name}")
            images = self.figures.get(name, {})
            if image_names(note) != images.keys() or not all(valid_image(Path(k), v) for k, v in images.items()):
                raise ValueError(f"Missing or invalid figures in {name}")
        for kind in ("interested", "skim"):
            section = getattr(self.briefing, kind)
            papers = {n.paper.name for n in self.notes if n.kind == kind}
            allowed = papers | ({n.paper.name for n in self.featured} if kind == "interested" else set())
            if (papers and not section) or (section and any(p.name not in allowed for p in section.papers)):
                raise ValueError(f"Missing or mismatched {kind} briefing")

    def save(self, path: Path | str | None = None) -> Path:
        self.validate()
        folder = Path(path) if path else self.path
        if folder is None:
            folder = library_dir() / "daily" / self.date.isoformat() / self.created.strftime("%Y%m%dT%H%M%S%fZ")
        folder = folder.expanduser().resolve()
        run = Run(
            day=self.date,
            created=self.created,
            submitted=self.submitted,
            notes=[n.paper for n in self.notes],
            flows=self.flows,
            bylines=self.bylines,
        )
        info = folder / "run.json"
        if info.exists() and Run.model_validate_json(info.read_bytes()).created != self.created:
            raise FileExistsError(f"Another Day is saved in {folder}")
        for note in self.notes:
            dest = folder / "reading" / note.paper.name
            for src, data in self.figures.get(note.paper.name, {}).items():
                save_file(image_path(dest, src), data)
            save_file(dest / "note.json", note.model_dump_json(indent=2, exclude_none=True).encode())
        save_file(folder / "related.json", RELATED.dump_json(self.related, indent=2))
        save_file(folder / "briefing.json", self.briefing.model_dump_json(indent=2).encode())
        save_file(folder / "glossary.json", self.glossary.model_dump_json(indent=2).encode())
        save_file(info, run.model_dump_json(indent=2).encode())
        self.path = folder
        return folder

    @classmethod
    def load(cls, path: Path | str) -> Self:
        folder = Path(path).expanduser().resolve()
        run = Run.model_validate_json((folder / "run.json").read_bytes())
        notes = []
        figures = {}
        for p in run.notes:
            src = folder / "reading" / p.name
            note = Note.model_validate_json((src / "note.json").read_bytes())
            if note.paper != p:
                raise ValueError(f"Wrong note in {src}")
            notes.append(note)
            if images := image_names(note):
                figures[p.name] = {key: image_path(src, key).read_bytes() for key in images}
        day = cls(
            date=run.day,
            created=run.created,
            notes=notes,
            figures=figures,
            submitted=run.submitted,
            flows=run.flows,
            related=RELATED.validate_json((folder / "related.json").read_bytes()),
            briefing=Briefing.model_validate_json((folder / "briefing.json").read_bytes()),
            glossary=DayGlossary.model_validate_json((folder / "glossary.json").read_bytes()),
            path=folder,
            bylines=run.bylines,
        )
        day.validate()
        return day

    def export_magazine(self, folder: Path | str) -> Path:
        from .publishing.magazine import export

        return export(self, Path(folder))

    def publish(self, *, local: Path | str | None = None) -> "PublishReport":
        from .publishing import publish

        return publish(self, local=local)


def save_file(path: Path, data: bytes):
    if not path.exists() or path.read_bytes() != data:
        write(path, data)
