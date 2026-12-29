import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .config import library_dir
from .day import resolve_notes, save_file, vocabulary
from .glossary import GlossaryResult, Mention, ReadingTerms, Review, Snapshot, snapshot
from .glossary.store import connection, snapshot_from_rows, snapshot_query
from .notes import Note, ReadingResult
from .papers import Paper, resolve
from .publishing.magazine import encode, illustrated, note_document, note_key
from .publishing.publish import definition_changes, reference_changes, register_versions
from .publishing.storage import Local


def _folder(paper: Paper) -> Path:
    return library_dir() / "featured" / paper.id[:4] / paper.name


def _manifest(paper: Paper, revision: str) -> Path:
    if len(revision) != 64 or any(c not in "0123456789abcdef" for c in revision):
        raise ValueError("Invalid note revision")
    return _folder(paper) / revision / "feature.json"


def _archive(result: ReadingResult, glossary: Snapshot) -> dict:
    note = result.note
    if note.kind != "featured":
        raise ValueError("Expected a Featured note")
    revision, files = note_document(note, result.figures)
    body, figures = illustrated(note, result.figures, files)
    mentions = note.mentions(body)
    known = {t.id: t for t in glossary.terms}
    terms = {}
    for key, mention in mentions.items():
        term = known.get(key) or mention.candidate
        if not term:
            raise ValueError(f"Unknown term {key}")
        terms[key] = term.model_dump(include={"name", "english", "definition", "aliases"})
    document = {
        "reference": note.paper.name,
        "revision": revision,
        "title": note.title,
        "original_title": note.original_title,
        "body": body,
        **({"source_body": note.body} if figures else {}),
        "contexts": {k: v.context for k, v in mentions.items()},
        "terms": terms,
        "figures": figures,
    }
    storage = Local(library_dir())
    for key, data in files.items():
        storage.put(key, data, "application/octet-stream")
    archive = _manifest(note.paper, revision).parent
    if not archive.is_dir():
        archive.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=archive.parent) as tmp:
            result.export(Path(tmp) / revision).rename(archive)
    return document


def _select(paper: Paper, document: dict) -> Path:
    path = _folder(paper) / "feature.json"
    data = encode(document).encode()
    save_file(_manifest(paper, document["revision"]), data)
    save_file(path, data)
    return path


def save_featured(result: ReadingResult, glossary: Snapshot) -> Path:
    document = _archive(result, glossary)
    with connection(None, write=True) as db:
        db.execute(*register_versions({result.note.paper.name: document["revision"]}))
    return _select(result.note.paper, document)


def feature(paper: str | Paper, *, force: bool = False) -> Path:
    if isinstance(paper, str):
        paper = resolve(paper)
    manifest = _folder(paper) / "feature.json"
    if manifest.is_file() and not force:
        return manifest
    from .writing import write_featured_note

    glossary = snapshot()
    return save_featured(write_featured_note(paper, snapshot=glossary, force=force), glossary)


def _read(paper: Paper, document: dict, known: set[str]) -> Note:
    folder = _manifest(paper, document["revision"]).parent
    if document["reference"] != paper.name:
        raise ValueError(f"Invalid Featured manifest for {paper.name}")
    raw = ReadingTerms.model_validate_json((folder / "terms.json").read_bytes()).terms
    terms = {
        key: Mention(context=context, candidate=raw[key].candidate if key in raw and key not in known else None)
        for key, context in document["contexts"].items()
    }
    title = document["title"]
    body = json.loads(Local(library_dir()).get(note_key(paper.name, document["revision"])))["body"]
    return Note(
        paper=paper, kind="featured", original_title=document["original_title"], title=title, body=body, terms=terms
    )


def _with_assets(note: Note, revision: str) -> ReadingResult:
    folder = _manifest(note.paper, revision).parent
    figures = folder / "figures"

    def optional(name: str):
        path = folder / name
        return path.read_text() if path.exists() else None

    return ReadingResult(
        note,
        {str(p.relative_to(figures)): p.read_bytes() for p in figures.rglob("*") if p.is_file()},
        (folder / "draft.md").read_text(),
        optional("reader-report.md"),
        optional("process.md"),
    )


def feature_glossary(papers: list[Paper]) -> GlossaryResult:
    before = snapshot()
    known = {t.id for t in before.terms} | before.reserved.keys()
    paths = [_folder(p) / "feature.json" for p in papers]
    documents = [json.loads(path.read_bytes()) for path in paths]
    notes = [_read(p, doc, known) for p, doc in zip(papers, documents)]
    if any(ref.candidate for n in notes for ref in n.terms.values()):
        from .glossary import collect

        result = collect(notes, snapshot=before)
    else:
        result = Review().resolve(notes, before)
    resolved = resolve_notes(notes, result)
    definitions = vocabulary(resolved, (*before.terms, *result.new_terms), result.relations, result.updates)
    final = Snapshot(terms=definitions.terms)
    outputs = [
        _archive(_with_assets(note, doc["revision"]), final) if note != original else doc
        for original, note, doc in zip(notes, resolved, documents)
    ]
    versions = {doc["reference"]: doc["revision"] for doc in outputs}
    refs = [[r.paper.name, r.term_id, versions[r.paper.name], r.context] for r in result.paper_terms]
    with connection(None, write=True) as db:
        if snapshot_from_rows(db.execute(snapshot_query(True))) != before:
            raise ValueError("Glossary changed during review. Run feature-glossary again.")
        for path, original in zip(paths, documents):
            if json.loads(path.read_bytes()) != original:
                raise ValueError(f"Featured note changed during review: {path}")
        db.execute(*register_versions(versions))
        for statement, params in definition_changes(definitions) + reference_changes(list(versions.items()), refs):
            db.execute(statement, params)
    for paper, doc in zip(papers, outputs):
        _select(paper, doc)
    return result


def selections(day: str) -> dict[str, str]:
    with connection(None) as db:
        row = db.execute("SELECT record FROM feature_selections WHERE day=?", (day,)).fetchone()
    record = json.loads(row["record"]) if row else {}
    if not record.get("completed"):
        raise ValueError(f"No completed Featured selections for {day}")
    if record.get("batch"):
        raise ValueError(f"Featured generation is still in progress for {day}")
    try:
        return {f"{key}v{record['versions'][key]}": record["revisions"][key] for key in record["completed"]}
    except KeyError as error:
        raise ValueError(f"Missing Featured version for {day}: {error}") from error
