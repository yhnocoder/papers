import gzip
import json
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from axv2 import Briefing, BriefingSection, Day, Note, ReadingResult, RelatedPaper, glossary
from axv2.publishing import current_glossary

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
