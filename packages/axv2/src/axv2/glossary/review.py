import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import Field

from ..papers import Paper
from .models import Model, Note, PaperTerm, Reference, Snapshot, Term, TermId
from .search import GlossaryIndex

type Decisions = dict[str, dict[TermId, Reference | None]]
type Relations = tuple[tuple[TermId, TermId], ...]


class GlossaryResult(Model):
    new_terms: tuple[Term, ...]
    relations: Relations
    paper_terms: tuple[PaperTerm, ...]
    bodies: dict[str, str]
    mappings: dict[str, dict[TermId, TermId | None]]


def _unique(pairs: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


class Review(Model):
    new_terms: tuple[Term, ...] = ()
    decisions: Decisions = Field(default_factory=dict)
    relations: Relations = ()

    @classmethod
    def read(cls, folder: Path) -> "Review":
        values = {}
        for name in cls.model_fields:
            file = folder / f"{name}.json"
            if file.is_symlink() or not file.is_file():
                raise ValueError(f"Expected a regular {file.name}")
            values[name] = json.loads(file.read_text(encoding="utf-8"), object_pairs_hook=_unique)
        return cls.model_validate(values)

    def resolve(self, notes: Iterable[Note], snapshot: Snapshot) -> GlossaryResult:
        notes = tuple(notes)
        known = {t.id: t for t in snapshot.terms}
        existing = set(known)
        for term in self.new_terms:
            if term.id in known or term.id in snapshot.reserved:
                raise ValueError(f"Existing or reserved ID: {term.id}")
            if term.related_to:
                raise ValueError("Use relations.json for related concepts")
            known[term.id] = term
        if extra := self.decisions.keys() - {n.paper.name for n in notes}:
            raise ValueError(f"Unknown papers in decisions: {sorted(extra)}")

        bodies, refs, mappings = {}, [], {}
        for note in notes:
            name = note.paper.name
            if name in bodies:
                raise ValueError(f"Duplicate paper: {name}")
            changes = self.decisions.get(name, {})
            mentions = note.mentions(note.body)
            for key, item in mentions.items():
                if item.candidate is None:
                    if key not in existing:
                        raise ValueError(f"{name}: unknown term {key} needs a candidate")
                    if key in changes:
                        changed = changes[key]
                        if not item.context or changed is None or changed.id != key:
                            raise ValueError(f"{name}: only the context of an existing term can change: {key}")
            body, contexts = note.resolve(note.body, changes, known)
            bodies[name] = body
            refs.extend(PaperTerm(paper=note.paper, term_id=key, context=c) for key, c in contexts.items())
            mappings[name] = {key: ref.id if ref else None for key, ref in changes.items()}

        if unused := {t.id for t in self.new_terms} - {r.term_id for r in refs}:
            raise ValueError(f"Unreferenced new terms: {sorted(unused)}")
        edges = set()
        for a, b in self.relations:
            if a == b or a not in known or b not in known:
                raise ValueError(f"Invalid term relation: {a}, {b}")
            if b not in known[a].related_to:
                edges.add((min(a, b), max(a, b)))
        return GlossaryResult(
            new_terms=self.new_terms,
            relations=tuple(sorted(edges)),
            paper_terms=tuple(refs),
            bodies=bodies,
            mappings=mappings,
        )


def prepare(notes: Iterable[Note], snapshot: Snapshot) -> dict[str, str]:
    index = GlossaryIndex(snapshot.terms)
    papers, candidates, contexts = {}, [], {}
    for note in notes:
        name = note.paper.name
        if name in papers:
            raise ValueError(f"Duplicate paper: {name}")
        papers[name] = {"paper": name, "title": note.title, "summary": note.summary}
        for key, mention in sorted(note.mentions(note.body).items()):
            if candidate := mention.candidate:
                matches = dict.fromkeys(
                    match.term.id
                    for q in (key, candidate.name, candidate.english, *candidate.aliases)
                    for match in index.search(q)
                )
                candidates.append({"paper": name, "id": key, **candidate.model_dump(), "matches": list(matches)})
            else:
                try:
                    term = index.get(key)
                except KeyError as error:
                    raise ValueError(f"{name}: unknown term {key} needs a candidate") from error
                if mention.context:
                    contexts.setdefault(key, {"papers": {}})["definition"] = term.definition
            if mention.context:
                contexts.setdefault(key, {"papers": {}})["papers"][name] = mention.context

    if not candidates and not contexts:
        return {}
    return {
        "glossary.json": snapshot.model_dump_json(),
        "papers.jsonl": "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in papers.values()),
        "candidates.json": json.dumps(candidates, ensure_ascii=False, indent=2),
        "contexts.json": json.dumps(contexts, ensure_ascii=False, indent=2),
    }


def check(folder: Path, files: dict[str, str] | None = None) -> Review:
    def load(name: str) -> str:
        return files[name] if files is not None else (folder / name).read_text(encoding="utf-8")

    review = Review.read(folder)
    terms: dict[str, dict] = {}
    for item in json.loads(load("candidates.json")):
        paper, key = item.pop("paper"), item.pop("id")
        item.pop("matches")
        terms.setdefault(paper, {})[key] = {"candidate": item}
    for key, entry in json.loads(load("contexts.json")).items():
        for paper, context in entry["papers"].items():
            terms.setdefault(paper, {}).setdefault(key, {})["context"] = context
    notes = []
    for line in load("papers.jsonl").splitlines():
        row = json.loads(line)
        name = row["paper"]
        identifier, version = name.split("v")
        notes.append(
            Note(
                paper=Paper(id=identifier, version=int(version)), title=row["title"], body="", terms=terms.get(name, {})
            )
        )
    review.resolve(notes, Snapshot.model_validate_json(load("glossary.json")))
    return review
