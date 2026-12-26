import json
import mimetypes
import os
from dataclasses import dataclass
from datetime import UTC
from hashlib import sha256
from pathlib import Path

from .. import glossary
from ..day import Day
from ..glossary import Snapshot
from ..glossary.store import term_from_row
from .storage import Cloudflare, Row, Statement, Storage, schema, target


@dataclass(frozen=True)
class PublishReport:
    day: str
    revision: str
    changed: tuple[str, ...]
    removed: tuple[str, ...]
    uploaded: int
    published: bool


def current_glossary() -> Snapshot:
    if os.getenv("AXV2_PUBLISH_DIR") or not os.getenv("AXV2_D1_DATABASE_ID"):
        return glossary.snapshot()
    db = Cloudflare()
    if not db.batch([("SELECT name FROM sqlite_master WHERE type='table' AND name='terms'", [])])[0]:
        return Snapshot()
    rows = db.batch([("SELECT * FROM terms ORDER BY id", [])])[0]
    return Snapshot(
        terms=tuple(term_from_row(row) for row in rows if not row["archived_at"]),
        reserved=tuple(row["id"] for row in rows if row["archived_at"]),
    )


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value: object) -> str:
    return sha256(encode(value).encode()).hexdigest()


def documents(day: Day) -> tuple[dict[str, Row], dict[str, dict[str, bytes]]]:
    rows = {}
    objects = {}
    for note in day.notes:
        name = note.paper.name
        files = {}
        images = {}
        for src, data in day.figures.get(name, {}).items():
            key = f"figures/{sha256(data).hexdigest()}{Path(src).suffix.lower()}"
            images[f"figures/{src}"] = key
            files[key] = data
        document = note.model_dump(mode="json", include={"paper", "title", "original_title", "body"})
        document["figures"] = images
        version = digest(document)
        files[f"papers/{name}/{version}.json"] = encode(dict(document, annotations=[])).encode()
        objects[name] = files
        rows[name] = {
            "paper": name,
            "tier": note.kind,
            "title": note.title,
            "original_title": note.original_title,
            "summary": None,
            "revision": version,
            "refs_hash": digest({k: m.context for k, m in note.terms.items()}),
        }
    for related in day.related:
        name = related.paper.name
        rows[name] = {
            "paper": name,
            "tier": "related",
            "title": related.title,
            "original_title": related.title,
            "summary": related.summary,
            "revision": None,
            "refs_hash": digest({}),
        }
    for name, row in rows.items():
        row.update(day=day.date.isoformat(), submitted_at=day.submitted[name].astimezone(UTC).isoformat())
    return rows, objects


def term_changes(day: Day, replace: set[str]) -> list[Statement]:
    terms = [t.model_dump(mode="json", exclude={"related_to"}) for t in day.glossary.terms]
    edges = sorted({edge for a, b in day.glossary.relations for edge in ((a, b), (b, a))})
    refs = [
        [note.paper.name, key, item.context]
        for note in day.notes
        if note.paper.name in replace
        for key, item in note.terms.items()
    ]
    statements = []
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
        statements.append(
            (
                """
            WITH edges AS (SELECT value->>0 AS a, value->>1 AS b FROM json_each(?))
            UPDATE terms SET related_to=(
                SELECT json_group_array(value) FROM (
                    SELECT value FROM json_each(terms.related_to)
                    UNION SELECT b FROM edges WHERE a=terms.id
                )
            ), updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now')
            WHERE EXISTS (SELECT 1 FROM edges
                WHERE a=terms.id AND b NOT IN (SELECT value FROM json_each(terms.related_to)))
        """,
                [encode(edges)],
            )
        )
    if replace:
        statements.append(
            ("DELETE FROM paper_terms WHERE paper IN (SELECT value FROM json_each(?))", [encode(sorted(replace))])
        )
    if refs:
        statements.append(
            (
                """
            INSERT INTO paper_terms(paper,term_id,context)
            SELECT value->>0,value->>1,value->>2 FROM json_each(?)
        """,
                [encode(refs)],
            )
        )
    return statements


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
    revision = digest([rows, briefing, links])
    generation = day.created.astimezone(UTC).isoformat()
    if not storage.batch([("SELECT name FROM sqlite_master WHERE type='table' AND name='editions'", [])])[0]:
        storage.batch(schema())
    editions, entries = storage.batch(
        [("SELECT * FROM editions WHERE day=?", [date]), ("SELECT * FROM papers WHERE day=?", [date])]
    )
    current = editions[0] if editions else None
    if current and current["revision"] == revision:
        return PublishReport(date, revision, (), (), 0, False)
    if current and current["generated_at"] > generation:
        raise ValueError(f"A newer Day has already been published for {date}")
    previous = {row["paper"]: row for row in entries}
    changed = tuple(sorted(k for k in rows if rows[k] != previous.get(k)))
    removed = tuple(sorted(previous.keys() - rows.keys()))
    versions = [k for k in changed if k in objects and rows[k]["revision"] != previous.get(k, {}).get("revision")]
    replace = {k for k in changed if rows[k]["refs_hash"] != previous.get(k, {}).get("refs_hash")}
    files = {path: data for name in versions for path, data in objects[name].items()}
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
        )
    ]
    if removed:
        statements.append(
            ("DELETE FROM papers WHERE day=? AND paper IN (SELECT value FROM json_each(?))", [date, encode(removed)])
        )
    if versions:
        history = [[k, rows[k]["revision"], f"papers/{k}/{rows[k]['revision']}.json"] for k in versions]
        statements.append(
            (
                """
            INSERT INTO note_versions(paper,revision,object_key)
            SELECT value->>0,value->>1,value->>2 FROM json_each(?) WHERE true
            ON CONFLICT(paper,revision) DO NOTHING
        """,
                [encode(history)],
            )
        )
    if changed:
        statements.append(
            (
                """
            INSERT INTO papers(paper,day,submitted_at,tier,title,original_title,summary,revision,refs_hash)
            SELECT value->>'paper',value->>'day',value->>'submitted_at',value->>'tier',
                value->>'title',value->>'original_title',value->>'summary',value->>'revision',value->>'refs_hash'
            FROM json_each(?) WHERE true
            ON CONFLICT(paper) DO UPDATE SET day=CASE WHEN papers.day=excluded.day THEN excluded.day END,
                submitted_at=excluded.submitted_at,tier=excluded.tier,title=excluded.title,
                original_title=excluded.original_title,summary=excluded.summary,
                revision=excluded.revision,refs_hash=excluded.refs_hash
        """,
                [encode([rows[k] for k in changed])],
            )
        )
    if replace or removed or not current or current["links_hash"] != links:
        statements.extend(term_changes(day, replace.union(removed)))
    storage.batch(statements)
    return PublishReport(date, revision, changed, removed, uploaded, True)
