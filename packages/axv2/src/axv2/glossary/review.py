import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from pydantic import Field

from ..papers import Paper
from .models import MARK, Definition, Model, Note, PaperTerm, Reference, Snapshot, Term, TermId
from .search import GlossaryIndex

type Decisions = dict[str, dict[TermId, Reference | None]]
type Relations = tuple[tuple[TermId, TermId], ...]


class GlossaryResult(Model):
    updates: dict[TermId, Definition] = Field(default_factory=dict)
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


def rebind(note: Note, snapshot: Snapshot) -> tuple[Note, dict[str, str | None]]:
    if not snapshot.reserved:
        return note, {}
    terms = note.mentions(note.body)
    moves = {
        key: snapshot.reserved[key].redirect_to
        for key, ref in terms.items()
        if key in snapshot.reserved and ref.candidate is None
    }
    if not moves:
        return note, {}
    for key, target in moves.items():
        ref = terms.pop(key)
        if target is not None:
            current = terms.get(target)
            if current and current.context and ref.context and current.context != ref.context:
                raise ValueError(f"{note.paper.name}: conflicting contexts after merging {key} into {target}")
            if current is None or (not current.context and ref.context):
                terms[target] = ref

    def replace(match):
        key, label = match.groups()
        if key not in moves:
            return match[0]
        text = label or snapshot.reserved[key].name
        return f"[[{moves[key]}|{text}]]" if moves[key] else text

    return note.model_copy(update={"body": MARK.sub(replace, note.body), "terms": terms}), moves


class Review(Model):
    updates: dict[TermId, Definition] = Field(default_factory=dict)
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
        for original in notes:
            note, moved = rebind(original, snapshot)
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
            mappings[name] = moved | {key: ref.id if ref else None for key, ref in changes.items()}

        if unused := {t.id for t in self.new_terms} - {r.term_id for r in refs}:
            raise ValueError(f"Unreferenced new terms: {sorted(unused)}")
        allowed = existing.intersection(r.term_id for r in refs) - set(snapshot.locked)
        if forbidden := self.updates.keys() - allowed:
            raise ValueError(f"Cannot revise locked, new or unreferenced terms: {sorted(forbidden)}")
        edges = set()
        for a, b in self.relations:
            if a == b or a not in known or b not in known:
                raise ValueError(f"Invalid term relation: {a}, {b}")
            if a in snapshot.locked or b in snapshot.locked:
                raise ValueError(f"Cannot edit relations of a locked term: {a}, {b}")
            if b not in known[a].related_to:
                edges.add((min(a, b), max(a, b)))
        return GlossaryResult(
            updates=self.updates,
            new_terms=self.new_terms,
            relations=tuple(sorted(edges)),
            paper_terms=tuple(refs),
            bodies=bodies,
            mappings=mappings,
        )


def prepare(notes: Iterable[Note], snapshot: Snapshot) -> dict[str, str]:
    index = GlossaryIndex(snapshot.terms)
    papers, candidates, contexts = {}, [], {}
    for original in notes:
        note, _ = rebind(original, snapshot)
        name = note.paper.name
        if name in papers:
            raise ValueError(f"Duplicate paper: {name}")
        mentions = note.mentions(note.body)
        papers[name] = {"paper": name, "title": note.title, "summary": note.summary, "terms": sorted(mentions)}
        for key, mention in sorted(mentions.items()):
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

    if not candidates and not contexts and not any(set(p["terms"]) - set(snapshot.locked) for p in papers.values()):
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
        for key in row["terms"]:
            terms.setdefault(name, {}).setdefault(key, {})
        notes.append(
            Note(
                paper=Paper(id=identifier, version=int(version)), title=row["title"], body="", terms=terms.get(name, {})
            )
        )
    review.resolve(notes, Snapshot.model_validate_json(load("glossary.json")))
    return review
