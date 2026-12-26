import json
import os
import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path

from ..papers import Paper
from ..papers.paper import parse
from .models import PaperTerm, Snapshot, Term
from .search import GlossaryIndex, Match

SCHEMA = Path(__file__).with_name("schema.sql")
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


@contextmanager
def connection(path: Path | None, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    if path is None:
        library = os.getenv("AXV2_PUBLISH_DIR")
        path = (
            Path(library) / "library.sqlite"
            if library
            else Path(os.getenv("AXV2_GLOSSARY_DB", Path.home() / ".local/share/axv2/glossary.sqlite"))
        )
    path = path.expanduser().resolve()
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    empty = not path.exists()
    target = path.as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(":memory:" if empty and not write else target, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if empty or write:
            db.executescript(SCHEMA.read_text())
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db


def term_from_row(row: sqlite3.Row | dict) -> Term:
    return Term(
        id=row["id"],
        name=row["name"],
        english=row["english"],
        definition=row["definition"],
        aliases=json.loads(row["aliases"]),
        related_to=json.loads(row["related_to"]),
    )


def _get(db: sqlite3.Connection, key: str, *, active: bool = False) -> Term:
    row = db.execute("SELECT * FROM terms WHERE id=?", (key,)).fetchone()
    if row is None or (active and row["archived_at"]):
        raise KeyError(f"Unknown or inactive term: {key}")
    if row["redirect_to"]:
        row = db.execute("SELECT * FROM terms WHERE id=?", (row["redirect_to"],)).fetchone()
    return term_from_row(row)


def snapshot(*, path: Path | None = None) -> Snapshot:
    with connection(path) as db:
        terms, reserved = [], []
        for row in db.execute("SELECT * FROM terms ORDER BY id"):
            if row["archived_at"]:
                reserved.append(row["id"])
            else:
                terms.append(term_from_row(row))
        return Snapshot(terms=tuple(terms), reserved=tuple(reserved))


def get(term_id: str, *, path: Path | None = None) -> Term:
    with connection(path) as db:
        return _get(db, term_id)


def search(query: str, limit: int = 5, *, path: Path | None = None) -> list[Match]:
    return GlossaryIndex(snapshot(path=path).terms).search(query, limit)


def detect(text: str, *, path: Path | None = None) -> list[Match]:
    return GlossaryIndex(snapshot(path=path).terms).detect(text)


def related(term_id: str, *, path: Path | None = None) -> list[Term]:
    with connection(path) as db:
        return [_get(db, key) for key in _get(db, term_id).related_to]


def papers(term_id: str, *, path: Path | None = None) -> list[PaperTerm]:
    with connection(path) as db:
        key = _get(db, term_id).id
        rows = db.execute("SELECT paper, context FROM paper_terms WHERE term_id=? ORDER BY paper", (key,))
        result = []
        for name, context in rows:
            paper = parse(name)
            if isinstance(paper, str):
                raise TypeError(f"Missing paper version in glossary: {name}")
            result.append(PaperTerm(paper=paper, term_id=key, context=context))
        return result


def references(paper: Paper, *, path: Path | None = None) -> dict[str, str | None]:
    with connection(path) as db:
        return dict(
            db.execute("SELECT term_id, context FROM paper_terms WHERE paper=? ORDER BY term_id", (paper.name,))
        )


def set_context(paper: Paper, term_id: str, context: str | None, *, path: Path | None = None) -> None:
    ref = PaperTerm(paper=paper, term_id=term_id, context=context)
    with connection(path, write=True) as db:
        changed = db.execute(
            "UPDATE paper_terms SET context=? WHERE paper=? AND term_id=?", (ref.context, paper.name, term_id)
        )
        if not changed.rowcount:
            raise KeyError(f"No reference from {paper.name} to {term_id}")


def replace_references(paper: Paper, refs: Mapping[str, str | None], *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        db.execute("DELETE FROM paper_terms WHERE paper=?", (paper.name,))
        for key, context in refs.items():
            ref = PaperTerm(paper=paper, term_id=key, context=context)
            _get(db, key, active=True)
            db.execute("INSERT INTO paper_terms VALUES(?,?,?)", (paper.name, key, ref.context))


def _edges(db: sqlite3.Connection, key: str, edges: set[str]) -> None:
    db.execute(f"UPDATE terms SET related_to=?, updated_at={NOW} WHERE id=?", (json.dumps(sorted(edges)), key))


def _link(db: sqlite3.Connection, key: str, edges: set[str]) -> None:
    if key in edges:
        raise ValueError(f"Term cannot relate to itself: {key}")
    previous = set(_get(db, key, active=True).related_to)
    for other in edges ^ previous:
        neighbors = set(_get(db, other, active=True).related_to)
        _edges(db, other, neighbors | {key} if other in edges else neighbors - {key})
    _edges(db, key, edges)


def add(term: Term, *, path: Path | None = None) -> Term:
    with connection(path, write=True) as db:
        db.execute(
            "INSERT INTO terms(id, name, english, definition, aliases) VALUES(?,?,?,?,?)",
            (term.id, term.name, term.english, term.definition, json.dumps(term.aliases, ensure_ascii=False)),
        )
        if term.related_to:
            _link(db, term.id, set(term.related_to))
        return _get(db, term.id)


def _update(db: sqlite3.Connection, key: str, changes: dict) -> Term:
    if "id" in changes:
        raise ValueError("Term IDs are immutable")
    old = _get(db, key, active=True)
    term = Term.model_validate(old.model_dump() | changes)
    db.execute(
        f"UPDATE terms SET name=?, english=?, definition=?, aliases=?, updated_at={NOW} WHERE id=?",
        (term.name, term.english, term.definition, json.dumps(term.aliases, ensure_ascii=False), key),
    )
    if term.related_to != old.related_to:
        _link(db, key, set(term.related_to))
    return _get(db, key)


def update(term_id: str, *, path: Path | None = None, **changes: object) -> Term:
    with connection(path, write=True) as db:
        return _update(db, term_id, changes)


def relate(a: str, b: str, *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        _link(db, a, set(_get(db, a, active=True).related_to) | {b})


def _archive(db: sqlite3.Connection, key: str, redirect: str | None = None) -> None:
    _link(db, key, set())
    db.execute(f"UPDATE terms SET archived_at={NOW}, redirect_to=? WHERE id=?", (redirect, key))


def archive(term_id: str, *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        _archive(db, term_id)


def delete(term_id: str, *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        term = _get(db, term_id)
        if term.id != term_id:
            raise ValueError("A merged ID is needed for historical references")
        if term.related_to:
            _link(db, term_id, set())
        try:
            db.execute("DELETE FROM terms WHERE id=?", (term_id,))
        except sqlite3.IntegrityError as error:
            raise ValueError(f"Term {term_id} is still referenced. Archive it instead.") from error


def merge(source: str, target: str, *, path: Path | None = None) -> Term:
    if source == target:
        raise ValueError("Cannot merge a term with itself")
    with connection(path, write=True) as db:
        src, dst = (_get(db, k, active=True) for k in (source, target))
        conflict = db.execute(
            """
            SELECT a.paper FROM paper_terms a JOIN paper_terms b USING(paper)
            WHERE a.term_id=? AND b.term_id=? AND a.context <> b.context LIMIT 1
            """,
            (source, target),
        ).fetchone()
        if conflict:
            raise ValueError(f"Resolve conflicting contexts for {conflict[0]} before merging")
        db.execute(
            """
            INSERT INTO paper_terms(paper,term_id,context)
            SELECT paper,?,context FROM paper_terms WHERE term_id=?
            ON CONFLICT(paper,term_id) DO UPDATE SET context=coalesce(paper_terms.context,excluded.context)
            """,
            (target, source),
        )
        db.execute("DELETE FROM paper_terms WHERE term_id=?", (source,))
        db.execute(f"UPDATE terms SET redirect_to=?, updated_at={NOW} WHERE redirect_to=?", (target, source))
        _archive(db, source, target)
        labels = [*dst.aliases, src.name, src.english, src.id, *src.aliases]
        return _update(
            db,
            target,
            {
                "aliases": list(dict.fromkeys(x for x in labels if x not in (dst.name, dst.english))),
                "related_to": sorted((set(src.related_to) | set(dst.related_to)) - {source, target}),
            },
        )
