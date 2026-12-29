import json
import mimetypes
from dataclasses import dataclass
from datetime import UTC
from hashlib import sha256
from pathlib import Path

from .. import glossary
from ..day import Day, DayGlossary
from ..glossary import Snapshot
from ..glossary.store import ADD_EDGES, INSERT_REFERENCES, snapshot_from_rows, snapshot_query
from .magazine import SCHEMA_VERSION, digest, documents, encode, magazine, note_key
from .storage import Cloudflare, Row, Statement, Storage, ensure_schema, remote_enabled, target


@dataclass(frozen=True)
class PublishReport:
    day: str
    revision: str
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    uploaded: int
    published: bool


def current_glossary() -> Snapshot:
    if not remote_enabled():
        return glossary.snapshot()
    db = Cloudflare()
    tables = db.batch([("SELECT name FROM sqlite_master WHERE name IN ('terms', 'term_locks')", [])])[0]
    if not tables:
        return Snapshot()
    return snapshot_from_rows(db.batch([(snapshot_query(locks=len(tables) == 2), [])])[0])


def definition_changes(glossary: DayGlossary) -> list[Statement]:
    terms = [t.model_dump(mode="json", exclude={"related_to"}) for t in glossary.terms]
    edges = sorted(glossary.relations)
    statements: list[Statement] = []
    if glossary.previous:
        updates = [
            dict(term, before=glossary.previous[term["id"]].model_dump(mode="json"))
            for term in terms
            if term["id"] in glossary.previous
        ]
        statements.append(
            (
                """
            UPDATE terms SET name=r.value->>'name', english=r.value->>'english',
                definition=r.value->>'definition', aliases=r.value->'aliases',
                updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            FROM json_each(?) r
            WHERE terms.id=r.value->>'id' AND archived_at IS NULL
                AND terms.id NOT IN (SELECT term_id FROM term_locks)
                AND terms.name=r.value->>'$.before.name' AND english=r.value->>'$.before.english'
                AND definition=r.value->>'$.before.definition' AND json(aliases)=r.value->'$.before.aliases'
            """,
                [encode(updates)],
            )
        )
    if terms:
        statements.append(
            (
                """
            INSERT INTO terms(id,name,english,definition,aliases)
            SELECT value->>'id',value->>'name',value->>'english',value->>'definition',value->'aliases'
            FROM json_each(?) WHERE true ON CONFLICT(id) DO NOTHING
        """,
                [encode(terms)],
            )
        )
    if edges:
        statements.append((ADD_EDGES, [encode(edges)]))
    return statements


def term_changes(day: Day, rows: dict[str, Row], replace: set[str]) -> list[Statement]:
    refs = [
        [note.paper.name, key, rows[note.paper.name]["revision"], item.context]
        for note in day.notes
        if note.paper.name in replace
        for key, item in note.terms.items()
    ]
    statements = definition_changes(day.glossary)
    targets = [(k, rows[k]["revision"]) for k in sorted(replace) if rows[k]["revision"]]
    statements.extend(reference_changes(targets, refs))
    return statements


def reference_changes(targets: list[tuple[str, str]], refs: list[list]) -> list[Statement]:
    statements: list[Statement] = []
    if targets:
        statements.append(
            (
                "DELETE FROM paper_terms WHERE (paper, revision) IN (SELECT value->>0,value->>1 FROM json_each(?))",
                [encode(targets)],
            )
        )
    if refs:
        statements.append((INSERT_REFERENCES, [encode(refs)]))
    return statements


def register_versions(versions: dict[str, str]) -> Statement:
    history = [[k, rev, note_key(k, rev)] for k, rev in versions.items()]
    return (
        """
        INSERT INTO note_versions(paper,revision,object_key)
        SELECT value->>0,value->>1,value->>2 FROM json_each(?) WHERE true
        ON CONFLICT(paper,revision) DO NOTHING
    """,
        [encode(history)],
    )


def publish(day: Day, *, local: Path | str | None = None) -> PublishReport:
    day.validate()
    if not day.notes and not day.related:
        raise ValueError("Cannot publish an empty day")
    return publish_to(day, target(local))


def publish_to(day: Day, storage: Storage) -> PublishReport:
    date = day.date.isoformat()
    rows, objects = documents(day)
    briefing = day.briefing.model_dump(mode="json")
    links = digest(sorted(day.glossary.relations))
    bylines = {name: value.model_dump() for name, value in day.bylines.items()}
    identity = [rows, briefing, links, bylines, day.glossary.model_dump(mode="json"), SCHEMA_VERSION]
    if day.featured:
        identity.append([note.paper.name for note in day.featured])
    revision = digest(identity)
    generation = day.created.astimezone(UTC).isoformat()
    ensure_schema(storage)
    editions, entries = storage.batch(
        [("SELECT * FROM editions WHERE day=?", [date]), ("SELECT * FROM papers WHERE day=?", [date])]
    )
    current = editions[0] if editions else None
    if current and current["revision"] == revision:
        return PublishReport(date, revision, (), (), 0, False)
    if current and current["generated_at"] > generation:
        raise ValueError(f"A newer Day has already been published for {date}")
    previous = {row["paper"]: row for row in entries}
    if not current:
        imported = storage.batch([("SELECT revision FROM magazines WHERE day=?", [date])])[0]
        if imported:
            data = storage.get(f"magazines/{imported[0]['revision']}/magazine.json")
            previous = {f"{p['id']}v{p['version']}": {} for p in json.loads(data)["papers"]}
    changed = tuple(sorted(k for k in rows if rows[k] != previous.get(k)))
    removed = tuple(sorted(previous.keys() - rows.keys()))
    versions = [k for k in changed if k in objects and rows[k]["revision"] != previous.get(k, {}).get("revision")]
    replace = {k for k in changed if rows[k]["refs_hash"] != previous.get(k, {}).get("refs_hash")}
    replace.update(versions)
    files = {path: data for name in versions for path, data in objects[name].items()}
    content, images = magazine(day, rows)
    magazine_revision = sha256(content).hexdigest()
    files.update(images)
    files[f"magazines/{magazine_revision}/magazine.json"] = content
    uploaded = 0
    for key, data in files.items():
        mime = mimetypes.guess_type(key)[0] or "application/octet-stream"
        uploaded += storage.put(key, data, mime)
    statements: list[Statement] = [
        (
            """
        INSERT INTO editions(day,interested,skim,generated_at,links_hash,revision)
        SELECT ?1,json_extract(?2,'$.interested.body'),json_extract(?2,'$.skim.body'),?3,?6,
            CASE WHEN COALESCE((SELECT revision FROM editions WHERE day=?1),'')=?4 THEN ?5 END
        WHERE true
        ON CONFLICT(day) DO UPDATE SET interested=excluded.interested,skim=excluded.skim,
            generated_at=excluded.generated_at,links_hash=excluded.links_hash,revision=excluded.revision,updated_at=excluded.updated_at
    """,
            [date, encode(briefing), generation, current["revision"] if current else "", revision, links],
        ),
        (
            """
            INSERT INTO magazines(day, revision) VALUES (?, ?)
            ON CONFLICT(day) DO UPDATE SET revision=excluded.revision
            """,
            [date, magazine_revision],
        ),
    ]
    if removed:
        statements.append(
            ("DELETE FROM papers WHERE day=? AND paper IN (SELECT value FROM json_each(?))", [date, encode(removed)])
        )
    if versions:
        statements.append(register_versions({k: rows[k]["revision"] for k in versions}))
    if changed:
        statements.append(
            (
                """
            INSERT INTO papers(paper,day,submitted_at,tier,title,original_title,summary,revision,refs_hash)
            SELECT value->>'paper',value->>'day',value->>'submitted_at',value->>'tier',
                value->>'title',value->>'original_title',value->>'summary',value->>'revision',value->>'refs_hash'
            FROM json_each(?) WHERE true
            ON CONFLICT(day,paper) DO UPDATE SET
                submitted_at=excluded.submitted_at,tier=excluded.tier,title=excluded.title,
                original_title=excluded.original_title,summary=excluded.summary,
                revision=excluded.revision,refs_hash=excluded.refs_hash
        """,
                [encode([rows[k] for k in changed])],
            )
        )
    if replace or day.glossary.previous or not current or current["links_hash"] != links:
        statements.extend(term_changes(day, rows, replace))
    storage.batch(statements)
    return PublishReport(date, revision, changed, removed, uploaded, True)
