import gzip
import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from axv2 import Briefing, BriefingSection, Day, Note, ReadingResult, RelatedPaper, glossary
from axv2.day import image_names
from axv2.featured import feature_glossary, save_featured
from axv2.publishing import current_glossary
from axv2.publishing.magazine import illustrated

FIXTURES = Path(__file__).parent / "fixtures"


def sample() -> Day:
    data = json.loads((FIXTURES / "day.json").read_text())
    note = Note.model_validate(data["note"])
    review = glossary.Review(
        new_terms=(glossary.Term.model_validate(data["term"]),),
        decisions={note.paper.name: {"opsd": glossary.Reference.model_validate(data["decision"]["opsd"])}},
    )
    snapshot = glossary.Snapshot()
    picture = "qwen3_fig5_pvi_elasticity_pvit.svg"
    images = {picture: gzip.decompress((FIXTURES / (picture + ".gz")).read_bytes())}
    return Day.assemble(
        date(2026, 12, 11),
        [ReadingResult(note, images, note.body)],
        [RelatedPaper.model_validate(data["related"])],
        Briefing(interested=BriefingSection(body=data["briefing"])),
        snapshot,
        review.resolve([note], snapshot),
        {k: datetime.fromisoformat(v) for k, v in data["submitted"].items()},
    )


def replace_batch():
    day = sample()
    first = day.notes[0]
    other = day.related.pop()
    second = first.model_copy(
        update={
            "paper": other.paper,
            "title": other.title,
            "body": other.summary,
            "terms": {},
        }
    )
    day.notes.append(second)
    day.validate()
    snapshot = glossary.Snapshot(terms=day.glossary.terms)
    short = first.model_copy(update={"body": first.body.split("![")[0].rstrip()})
    revised = second.model_copy(update={"body": other.summary.split("；")[0]})
    batch = [ReadingResult(n, {}, n.body) for n in (revised, short)]
    review = glossary.Review().resolve([revised, short], snapshot)
    invalid = ReadingResult(first, {}, first.body)
    try:
        day.replace_note([batch[0], invalid], glossary.Review().resolve([revised, first], snapshot))
    except ValueError as error:
        assert "Missing or invalid figures" in str(error)
    else:
        raise AssertionError("Accepted a batch with a missing image")
    assert day.notes == [first, second] and day.figures
    day.replace_note(batch, review, snapshot=snapshot)
    assert day.notes == [short, revised] and not day.figures


def versions(root: Path):
    from axv2 import PublishConflict
    from axv2.publishing.publish import publish_to
    from axv2.publishing.storage import Local

    library = root / "versions"
    original = sample()
    name = original.notes[0].paper.name
    assert original.diff().added == {name}
    first = original.publish(local=library)
    assert not original.diff()
    left = Day.current(original.date, local=library)
    right = Day.current(original.date, local=library)
    note = left[name]
    left[name] = note.model_copy(update={"title": note.original_title})
    assert left.diff().modified[name].changes == ["title"]
    right[name] = note.model_copy(update={"body": note.body.replace(".svg)", '.svg "width=70%")')})
    saved = right.save(root / "draft")
    second = left.publish(local=library)
    assert left.base_revision == second.revision and not left.diff()
    assert not left.publish(local=library).published
    right = Day.load(saved)
    assert right.base_revision == first.revision
    delta = right.diff()
    assert delta.modified[name].changes == ["body"] and "width=70%" in delta.modified[name].body
    assert right.diff(left).modified[name].changes == ["title", "body"]
    for stale in (right, sample()):
        try:
            stale.publish(local=library)
        except PublishConflict:
            pass
        else:
            raise AssertionError("Overwrote a new publication")
    assert right.diff() == delta and Day.current(left.date, local=library).notes == left.notes
    left[name] = right[name]
    third = left.publish(local=library)
    assert not left.diff()
    assert [v.revision for v in Day.history(left.date, local=library)] == [
        third.revision,
        second.revision,
        first.revision,
    ]
    old = Day.load_revision(left.date, first.revision[:12], local=library)
    assert old.notes == original.notes and old.figures == original.figures
    assert old.publish(local=library, force=True).revision == first.revision
    assert not old.diff()
    assert Day.current(left.date, local=library).notes == original.notes
    try:
        old[name] = note.model_copy(update={"paper": old.related[0].paper})
    except ValueError:
        pass
    else:
        raise AssertionError("Changed the paper identity by assignment")

    class RacingLocal(Local):
        def batch(self, statements):
            if any("INSERT INTO publications" in sql for sql, _ in statements):
                right.publish(local=library)
            return super().batch(statements)

    old[name] = note.model_copy(update={"title": note.original_title, "body": right[name].body})
    try:
        publish_to(old, RacingLocal(library))
    except PublishConflict:
        pass
    else:
        raise AssertionError("Concurrent publish overwrote another writer")
    assert old.base_revision == first.revision and old.diff()
    assert len(Day.history(old.date, local=library)) == 3
    assert Day.current(old.date, local=library).notes == right.notes
    print("Verified revisions, diffs, stale drafts, force, rollback and racing publishers")


def smoke(root: Path):
    day = sample()
    note = day.notes[0]
    files = day.figures[note.paper.name]
    src = "figures/" + next(iter(files))
    plain, sizes = illustrated(note, files, {})
    assert "display_width" not in next(iter(sizes.values()))
    for width in (50, 60, 70, 80, 100):
        marked = note.model_copy(update={"body": note.body.replace(src, f'{src} "width={width}%"')})
        assert image_names(marked) == set(files)
        rendered, figures = illustrated(marked, files, {})
        assert rendered == plain
        assert next(iter(figures.values()))["display_width"] == width
    for marker in ("width=90%", "min-width=70%"):
        invalid = note.model_copy(update={"body": note.body.replace(src, f'{src} "{marker}"')})
        try:
            image_names(invalid)
        except ValueError:
            pass
        else:
            raise AssertionError(f"Unexpected figure width accepted: {marker}")
    path = day.save()
    assert Day.load(path) == day
    assert day.publish().published
    assert not Day.load(path).diff()
    assert not Day.load(path).publish().published
    newer = sample()
    newer.save()
    assert newer.created > day.created
    assert Day.current("2026-12-11").created == day.created
    library = root / "library"
    db = library / "library.sqlite"
    assert glossary.references(day.notes[0].paper, path=db) == {
        "opsd": "论文的教师是冻结的原模型，各组训练只改变教师看到的特权上下文，目标函数为对称的 Jensen-Shannon 散度。"
    }
    assert not current_glossary().locked
    glossary.set_context(day.notes[0].paper, "opsd", "只改这版笔记里的用法。")
    original = Note.model_validate(json.loads((FIXTURES / "day.json").read_text())["note"])
    featured = original.model_copy(update={"kind": "featured"})
    reading = ReadingResult(featured, day.figures[featured.paper.name], featured.body)
    archive = save_featured(reading)
    assert ReadingResult.load(archive) == reading
    result = feature_glossary([reading], current_glossary())
    assert not result.new_terms
    assert glossary.references(featured.paper)["opsd"] == "只改这版笔记里的用法。"
    chosen = day.with_featured({featured.paper.name: archive.name})
    assert chosen.featured[0].kind == "featured" and not chosen.interested
    assert chosen.publish(local=root / "featured").published
    assert Day.current(day.date, local=root / "featured").featured == chosen.featured
    assert not day.featured
    assert not current_glossary().locked
    glossary.update("opsd", name="OPSD", path=db)
    assert current_glossary().locked == ("opsd",)
    assert current_glossary().terms[0].name == "OPSD"
    with sqlite3.connect(db) as conn:
        version = conn.execute("SELECT magazine_revision FROM publications").fetchone()[0]
        exported = day.export_magazine(root / "export")
        published = library / "objects" / "magazines" / version / "magazine.json"
        assert exported.read_bytes() == published.read_bytes()
        content = json.loads(exported.read_bytes())
        article = content["papers"][0]
        assert article["contexts"]["opsd"] == day.notes[0].terms["opsd"].context
        assert "[[@2612.17319v1|" in content["guides"]["interested"]
        assert all((exported.parent / src).is_file() for src in article["figures"])
        key = conn.execute("SELECT object_key FROM note_versions").fetchone()[0]
        old = library / "objects" / key
        data = json.loads(old.read_text())
        assert article["source_body"] == data["body"]
        data["annotations"] = [data["body"].splitlines()[0]]
        old.write_text(json.dumps(data, ensure_ascii=False))
        assert day.briefing.interested
        day.briefing = Briefing(interested=BriefingSection(body=day.briefing.interested.body.partition("。")[2]))
        day.save()
        assert Day.current(day.date).briefing != day.briefing
        day = Day.load(path)
        report = day.publish()
        assert Day.current(day.date).briefing == day.briefing
        assert report.published and not report.changed and report.uploaded == 1
        note = day.notes[0]
        assert glossary.references(note.paper)["opsd"] == "只改这版笔记里的用法。"
        short = note.model_copy(update={"body": note.body.split("![")[0].rstrip()})
        day.replace_note(ReadingResult(short, {}, short.body), glossary.Review().resolve([short], current_glossary()))
        day.save()
        assert Day.load(path) == day
        changed = day.publish()
        assert changed.changed == (note.paper.name,) and changed.uploaded == 2
        assert conn.execute("SELECT count(*) FROM note_versions").fetchone() == (2,)
        assert conn.execute("SELECT count(*) FROM papers").fetchone() == (2,)
        assert json.loads(old.read_text()) == data
        assert glossary.references(note.paper)["opsd"] == note.terms["opsd"].context
        assert glossary.get("opsd", path=db).name == "OPSD"
        assert not conn.execute("PRAGMA foreign_key_check").fetchall()
    print("Saved and reloaded a Day, published twice, updated briefing and note, retained annotations and glossary")

    review = glossary.Review(
        updates={
            "opsd": glossary.Definition(
                name="OPSD", english="On-Policy Self-Distillation", definition="学生在自己生成的轨迹上向同源教师学习。"
            )
        }
    )
    try:
        review.resolve([short], current_glossary())
    except ValueError as error:
        assert "locked" in str(error)
    else:
        raise AssertionError("A locked term was editable")
    glossary.set_locked("opsd", False)
    result = ReadingResult(short, {}, short.body)
    snapshot = current_glossary()
    day.replace_note(result, review.resolve([short], snapshot), snapshot=snapshot)
    glossary.update("opsd", definition="人工修订。")
    day.save()
    day = Day.load(path)
    assert day.publish().published
    assert glossary.get("opsd").definition == "人工修订。"
    glossary.set_locked("opsd", False)
    snapshot = current_glossary()
    day.replace_note(result, review.resolve([short], snapshot), snapshot=snapshot)
    assert day.publish().published
    assert glossary.get("opsd").definition == review.updates["opsd"].definition
    assert not current_glossary().locked
    print("Manual edits, versioned contexts, concurrent lock and subsequent unlocked revision verified")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as tmp,
        patch.dict(
            os.environ, {"HOME": tmp, "AXV2_OFFLINE": "1", "AXV_LIBRARY": str(Path(tmp) / "library")}, clear=True
        ),
    ):
        versions(Path(tmp))
        replace_batch()
        smoke(Path(tmp))
