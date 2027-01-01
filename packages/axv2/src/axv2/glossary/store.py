import json
import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from contextlib import closing, contextmanager
from pathlib import Path

from ..config import library_dir
from ..papers import Paper
from ..papers.paper import parse
from .models import PaperTerm, Retired, Snapshot, Term
from .search import GlossaryIndex, Match

SQL = Path(__file__).parent.parent / "sql"
SCHEMA = SQL / "glossary/schema.sql"
INSERT_REFERENCES = SCHEMA.with_name("references.sql").read_text()
ADD_EDGES = SCHEMA.with_name("edges.sql").read_text()
NOW = "strftime('%Y-%m-%dT%H:%M:%fZ', 'now')"


def schema_sql(*, published: bool = False) -> list[str]:
    scripts = [SCHEMA]
    if not published:
        scripts.extend(sorted((SQL / "migrations/library").glob("*.sql")))
    return [query.strip() for script in scripts for query in script.read_text().split(";") if query.strip()]


@contextmanager
def connection(path: Path | None, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    if path is None:
        path = library_dir() / "library.sqlite"
    path = path.expanduser().resolve()
    if write:
        path.parent.mkdir(parents=True, exist_ok=True)
    empty = not path.exists()
    target = path.as_uri() + ("?mode=rwc" if write else "?mode=ro")
    with closing(sqlite3.connect(":memory:" if empty and not write else target, uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if empty or write:
                tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if not {"paper_terms", "publications"}.issubset(tables):
                    for sql in schema_sql(published="publications" in tables):
                        db.execute(sql)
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


def snapshot_query(locks: bool) -> str:
    locked = "EXISTS(SELECT 1 FROM term_locks WHERE term_id=terms.id)" if locks else "0"
    return f"SELECT *, {locked} AS locked FROM terms ORDER BY id"


def snapshot_from_rows(rows: Iterable[sqlite3.Row | dict]) -> Snapshot:
    active, reserved, locked = {}, {}, []
    for row in rows:
        if row["archived_at"]:
            reserved[row["id"]] = row
        else:
            active[row["id"]] = term_from_row(row)
            if row["locked"]:
                locked.append(row["id"])
    retired = {
        key: Retired(name=row["name"], redirect_to=row["redirect_to"] if row["redirect_to"] in active else None)
        for key, row in reserved.items()
    }
    return Snapshot(terms=tuple(active.values()), reserved=retired, locked=tuple(locked))


def snapshot(*, path: Path | None = None) -> Snapshot:
    with connection(path) as db:
        locks = db.execute("SELECT 1 FROM sqlite_master WHERE name='term_locks'").fetchone() is not None
        return snapshot_from_rows(db.execute(snapshot_query(locks)))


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


def _revision(db: sqlite3.Connection, paper: Paper, revision: str | None) -> str:
    if revision is not None:
        return revision
    rows = db.execute(
        "SELECT DISTINCT revision FROM papers WHERE paper=? AND revision IS NOT NULL", (paper.name,)
    ).fetchall()
    if not rows:
        rows = db.execute("SELECT DISTINCT revision FROM paper_terms WHERE paper=?", (paper.name,)).fetchall()
    if len(rows) > 1:
        raise ValueError(f"Choose a note revision for {paper.name}")
    return rows[0][0] if rows else ""


def papers(term_id: str, *, path: Path | None = None, revision: str | None = None) -> list[PaperTerm]:
    with connection(path) as db:
        key = _get(db, term_id).id
        rows = db.execute(
            """SELECT paper, revision, context FROM paper_terms WHERE term_id=?
            AND (? IS NULL OR revision=?) ORDER BY paper, revision""",
            (key, revision, revision),
        )
        result = []
        for name, version, context in rows:
            paper = parse(name)
            if isinstance(paper, str):
                raise TypeError(f"Missing paper version in glossary: {name}")
            result.append(PaperTerm(paper=paper, term_id=key, context=context, revision=version or None))
        return result


def references(paper: Paper, *, path: Path | None = None, revision: str | None = None) -> dict[str, str | None]:
    with connection(path) as db:
        return dict(
            db.execute(
                "SELECT term_id, context FROM paper_terms WHERE paper=? AND revision=? ORDER BY term_id",
                (paper.name, _revision(db, paper, revision)),
            )
        )


def set_context(
    paper: Paper, term_id: str, context: str | None, *, path: Path | None = None, revision: str | None = None
) -> None:
    ref = PaperTerm(paper=paper, term_id=term_id, context=context)
    with connection(path, write=True) as db:
        key = _get(db, term_id).id
        version = _revision(db, paper, revision)
        changed = db.execute(
            "UPDATE paper_terms SET context=? WHERE paper=? AND revision=? AND term_id=?",
            (ref.context, paper.name, version, key),
        )
        if not changed.rowcount:
            raise KeyError(f"No reference from {paper.name} to {term_id}")
        db.execute(
            "INSERT OR REPLACE INTO context_edits(paper, revision, term_id, context) VALUES(?,?,?,?)",
            (paper.name, version, key, ref.context),
        )


def replace_references(
    paper: Paper, refs: Mapping[str, str | None], *, path: Path | None = None, revision: str | None = None
) -> None:
    with connection(path, write=True) as db:
        version = _revision(db, paper, revision)
        for key in refs:
            _get(db, key, active=True)
        rows = [
            [paper.name, key, version, PaperTerm(paper=paper, term_id=key, context=context).context]
            for key, context in refs.items()
        ]
        db.execute("DELETE FROM paper_terms WHERE paper=? AND revision=?", (paper.name, version))
        db.execute(INSERT_REFERENCES, (json.dumps(rows),))


def _link(db: sqlite3.Connection, key: str, edges: set[str]) -> None:
    if key in edges:
        raise ValueError("A term cannot relate to itself")
    for term_id in {key, *edges}:
        _get(db, term_id, active=True)
    db.execute(SCHEMA.with_name("neighbors.sql").read_text(), (key, json.dumps(sorted(edges))))


def _protect(db: sqlite3.Connection, key: str, locked: bool = True) -> None:
    for sql in SCHEMA.with_name("lock.sql" if locked else "unlock.sql").read_text().split(";"):
        if sql.strip():
            db.execute(sql, (key,))


def set_locked(term_id: str, locked: bool, *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        _get(db, term_id, active=True)
        _protect(db, term_id, locked)


def add(term: Term, *, path: Path | None = None) -> Term:
    with connection(path, write=True) as db:
        db.execute(
            "INSERT INTO terms(id, name, english, definition, aliases) VALUES(?,?,?,?,?)",
            (term.id, term.name, term.english, term.definition, json.dumps(term.aliases, ensure_ascii=False)),
        )
        if term.related_to:
            _link(db, term.id, set(term.related_to))
        _protect(db, term.id)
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
    _protect(db, key)
    return _get(db, key)


def update(term_id: str, *, path: Path | None = None, **changes: object) -> Term:
    with connection(path, write=True) as db:
        return _update(db, term_id, changes)


def relate(a: str, b: str, *, path: Path | None = None) -> None:
    with connection(path, write=True) as db:
        _link(db, a, set(_get(db, a, active=True).related_to) | {b})
        _protect(db, a)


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
        conflict = db.execute(SCHEMA.with_name("conflicts.sql").read_text(), (source, target)).fetchone()
        if conflict:
            raise ValueError(f"Resolve conflicting contexts for {conflict[0]} before merging")
        for statement in SCHEMA.with_name("merge.sql").read_text().split(";"):
            if statement.strip():
                db.execute(statement, {"source": source, "target": target})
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
