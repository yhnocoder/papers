import json
import re
import struct
from datetime import UTC
from hashlib import sha256
from pathlib import Path

from ..config import library_dir
from ..day import Day, save_file
from ..glossary import Mention, references
from ..glossary.store import connection
from ..notes import IMAGE, LINK, Note
from ..papers import Paper
from ..papers.figures import render_svg
from ..related import RelatedPaper
from .storage import Local, Row

SCHEMA_VERSION = 1


def encode(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(value: object) -> str:
    return sha256(encode(value).encode()).hexdigest()


def note_key(name: str, revision: str) -> str:
    return f"papers/{name[:4]}/{name}/{revision}.json"


def note_document(note: Note, figures: dict[str, bytes]) -> tuple[str, dict[str, bytes]]:
    name = note.paper.name
    files = {}
    images = {}
    for src, data in figures.items():
        key = f"figures/{sha256(data).hexdigest()}{Path(src).suffix.lower()}"
        images[f"figures/{src}"] = key
        files[key] = data
    document = note.model_dump(mode="json", include={"paper", "title", "original_title", "body"})
    document["figures"] = images
    version = digest(document)
    files[note_key(name, version)] = encode(dict(document, annotations=[])).encode()
    return version, files


def load_version(paper: Paper, revision: str, kind: str) -> tuple[Note, dict[str, bytes]]:
    storage = Local(library_dir())
    with connection(storage.db) as db:
        row = db.execute(
            "SELECT object_key FROM note_versions WHERE paper=? AND revision=?", (paper.name, revision)
        ).fetchone()
    if not row:
        raise ValueError(f"Unknown note revision: {paper.name} {revision}")
    document = json.loads(storage.get(row["object_key"]))
    content = {k: document[k] for k in ("paper", "title", "original_title", "body", "figures")}
    if digest(content) != revision or Paper.model_validate(content["paper"]) != paper:
        raise ValueError(f"Invalid archived note: {paper.name} {revision}")
    files = {}
    for name, key in content.pop("figures").items():
        data = storage.get(key)
        if Path(key).stem != sha256(data).hexdigest():
            raise ValueError(f"Invalid figure for {paper.name}: {key}")
        files[name.removeprefix("figures/")] = data
    terms = {key: Mention(context=context) for key, context in references(paper, revision=revision).items()}
    return Note.model_validate(dict(content, kind=kind, terms=terms)), files


def documents(day: Day) -> tuple[dict[str, Row], dict[str, dict[str, bytes]]]:
    rows = {}
    objects = {}
    for note in day.notes:
        name = note.paper.name
        version, files = note_document(note, day.figures.get(name, {}))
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


def display_image(src: str, data: bytes) -> bytes:
    match Path(src).suffix.lower():
        case ".png":
            return data
        case ".svg":
            return render_svg(data)
        case _:
            import pymupdf

            return pymupdf.Pixmap(data).tobytes("png")


def illustrated(note: Note, files: dict[str, bytes], images: dict[str, bytes]) -> tuple[str, dict]:
    figures, paths = {}, {}
    for src, data in files.items():
        png = display_image(src, data)
        key = f"figures/{sha256(png).hexdigest()}.png"
        images[key] = png
        paths[f"figures/{src}"] = key
        width, height = struct.unpack(">II", png[16:24])
        figures[key] = {"width": width, "height": height}

    def replace(match: re.Match[str]) -> str:
        key = paths[match[2]]
        if match[3]:
            figures[key]["display_width"] = int(match[3])
        return f"![{match[1]}]({key})"

    return IMAGE.sub(replace, note.body), figures


def article(day: Day, item: Note | RelatedPaper, row: Row, images: dict[str, bytes]) -> Row:
    name = item.paper.name
    byline = day.bylines.get(name)
    figures, contexts = {}, {}
    body = None
    if isinstance(item, Note):
        body, figures = illustrated(item, day.figures.get(name, {}), images)
        contexts = {k: ref.context for k, ref in item.terms.items()}
    return {
        "id": item.paper.id,
        "version": item.paper.version,
        "authors": byline.authors if byline else "",
        "directions": byline.directions if byline else [],
        "tier": row["tier"],
        "title": row["title"],
        "original_title": row["original_title"],
        "summary": row["summary"],
        "revision": row["revision"],
        "body": body,
        **({"source_body": item.body} if isinstance(item, Note) and figures else {}),
        "contexts": contexts,
        "figures": figures,
    }


def magazine(day: Day, rows: dict[str, Row]) -> tuple[bytes, dict[str, bytes]]:
    images = {}
    guides = {}
    priority = {}
    for tier in ("interested", "skim"):
        section = getattr(day.briefing, tier)
        guides[tier] = None
        if section:
            for paper in section.papers:
                priority.setdefault(paper.name, len(priority))
            guides[tier] = LINK.sub(r"[[@\g<id>v\g<version>|\g<label>]]", section.body)

    def order(item: Note | RelatedPaper):
        name = item.paper.name
        return priority.get(name, len(priority)), day.submitted[name], name

    ordered = [
        *day.featured,
        *sorted(day.interested, key=order),
        *sorted(day.skim, key=order),
        *sorted(day.related, key=order),
    ]
    papers = [article(day, item, rows[item.paper.name], images) for item in ordered]
    terms = {t.id: t.model_dump(include={"name", "english", "definition", "aliases"}) for t in day.glossary.terms}
    content = {
        "schema": SCHEMA_VERSION,
        "date": day.date.isoformat(),
        "guides": guides,
        "terms": terms,
        "relations": sorted(day.glossary.relations),
        "papers": papers,
    }
    return encode(content).encode(), images


def export(day: Day, folder: Path) -> Path:
    day.validate()
    rows, _ = documents(day)
    content, images = magazine(day, rows)
    for key, data in images.items():
        save_file(folder / key, data)
    path = folder / "magazine.json"
    save_file(path, content)
    return path
