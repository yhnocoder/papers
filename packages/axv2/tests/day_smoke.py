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
    path = day.save(root / "day")
    assert Day.load(path) == day
    assert day.publish().published
    assert not Day.load(path).publish().published
    library = root / "library"
    db = library / "library.sqlite"
    assert glossary.references(day.notes[0].paper, path=db) == {
        "opsd": "论文的教师是冻结的原模型，各组训练只改变教师看到的特权上下文，目标函数为对称的 Jensen-Shannon 散度。"
    }
    assert not current_glossary().locked
    glossary.set_context(day.notes[0].paper, "opsd", "只改这版笔记里的用法。")
    original = Note.model_validate(json.loads((FIXTURES / "day.json").read_text())["note"])
    featured = original.model_copy(update={"kind": "featured"})
    manifest = save_featured(
        ReadingResult(featured, day.figures[featured.paper.name], featured.body), current_glossary()
    )
    revision = json.loads(manifest.read_text())["revision"]
    result = feature_glossary([featured.paper])
    assert not result.new_terms
    assert json.loads(manifest.read_text())["revision"] == revision
    assert glossary.references(featured.paper, revision=revision)["opsd"] == "只改这版笔记里的用法。"
    chosen = day.with_featured({featured.paper.name: revision})
    assert chosen.featured[0].kind == "featured" and not chosen.interested
    assert chosen.publish(local=root / "featured").published
    assert not day.featured
    assert not current_glossary().locked
    glossary.update("opsd", name="OPSD", path=db)
    assert current_glossary().locked == ("opsd",)
    assert current_glossary().terms[0].name == "OPSD"
    with sqlite3.connect(db) as conn:
        version = conn.execute("SELECT revision FROM magazines").fetchone()[0]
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
        report = Day.load(path).publish()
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
    assert Day.load(path).publish().published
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
        smoke(Path(tmp))
