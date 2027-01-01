import json
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch
from zipfile import ZipFile


def smoke(home: Path):
    from day_smoke import FIXTURES, sample
    from prefect.client.orchestration import get_client
    from prefect.client.schemas.filters import FlowRunFilter, FlowRunFilterId

    from axv2 import Day, PublishConflict, ReadingResult, feature, glossary, publish_featured
    from axv2.config import library_dir
    from axv2.featured import load_featured, save_featured, write_featured
    from axv2.papers import CONVERTER_VERSION
    from axv2.writing import ReadingPaper
    from axv2.writing.flow import write_batch

    day = sample()
    base = day.publish().revision
    original = day.notes[0]
    paper = original.paper
    featured = original.model_copy(update={"kind": "featured", "title": original.original_title})
    result = ReadingResult(featured, day.figures[paper.name], original.body)
    barrier = Barrier(2, timeout=30)

    prepared = ReadingPaper(
        paper=paper,
        title=original.original_title,
        source="html",
        converter_version=CONVERTER_VERSION["html"],
        abstract=original.body,
        kind="featured",
    )

    def replay(batch, *args, **kwargs):
        assert batch == [prepared]
        barrier.wait()
        return [result]

    def failed_translation(*args):
        barrier.wait()
        raise FileNotFoundError("tongtu")

    with (
        patch("axv2.writing.flow.prepare_reading", return_value=([prepared], {})) as prepare,
        patch.object(write_batch, "fn", replay),
        patch("axv2.writing.feature.translate", failed_translation),
    ):
        progress = home / "progress"
        with patch.dict(os.environ, AXV_FEATURE_PROGRESS=str(progress)):
            saved = feature(paper)
        stages = progress.read_text().splitlines()
        assert stages.index("preparing") < stages.index("written")
        assert stages.index("translating") < stages.index("translation_failed")
        prepare.assert_called_once_with([paper.name], "featured")
    assert ReadingResult.load(saved) == result
    assert Day.current(day.date).base_revision == base
    assert not list(home.rglob("feature.json"))
    with get_client(sync_client=True) as client:
        run = next(r for r in client.read_flow_runs() if r.parent_task_run_id is None)
        assert run.state and run.state.is_completed()
        tasks = client.read_task_runs(flow_run_filter=FlowRunFilter(id=FlowRunFilterId(any_=[run.id])))
        assert any(t.name.startswith("Translate") and t.state and t.state.is_failed() for t in tasks)
        assert any(t.name.startswith("Write") and t.state and t.state.is_completed() for t in tasks)

    source = home / "fixture.pdf"
    with ZipFile(FIXTURES / "papers.zip") as bundle:
        source.write_bytes(bundle.read("2612.17241v1/arxiv.pdf"))
    with (
        patch("axv2.writing.write_featured_note", side_effect=AssertionError("Expected saved draft")),
        patch("axv2.translation.shutil.which", return_value="tongtu"),
        patch("axv2.translation._run", return_value=source) as retry,
    ):
        assert feature(paper) == saved
        assert feature(paper) == saved
        assert retry.call_count == 1

    with patch("axv2.writing.write_featured_note", side_effect=ValueError("Write failed")):
        try:
            feature(paper, force=True)
        except ValueError as exc:
            assert str(exc) == "Write failed"
        else:
            raise AssertionError("A failed write produced a successful flow")
    assert ReadingResult.load(saved) == result
    assert not Day.current(day.date).featured
    print("Verified overlapping tasks, optional failure, translation retry, draft reuse and mandatory write")

    def resume():
        barrier.wait()
        return write_featured(paper)

    with (
        patch.dict(os.environ, {"AXV_LIBRARY": str(home / "restart")}),
        patch("axv2.writing.write_featured_note", return_value=result) as writer,
        ThreadPoolExecutor(max_workers=2) as workers,
    ):
        first, second = workers.submit(resume), workers.submit(resume)
        assert first.result() == second.result()
        writer.assert_called_once_with(paper, snapshot=glossary.snapshot(), force=False)
    try:
        day.with_featured()
    except ValueError as error:
        assert "No unpublished Featured drafts" in str(error)
    else:
        raise AssertionError("A saved draft was mistaken for a Mac selection")
    print("Verified duplicate launch reuses one draft and unselected work remains unpublished")

    replacement = replace(result, note=featured.model_copy(update={"title": original.title}))
    assert save_featured(replacement) != saved
    drafts = {paper.name: saved.name}
    date = day.date.isoformat()
    published = publish_featured(date, drafts, base=base)
    current = Day.current(date)
    assert current.featured == [featured] and current.briefing == day.briefing
    assert current.related == day.related and current.figures == day.figures
    try:
        publish_featured(date, drafts, base=base)
    except PublishConflict:
        pass
    else:
        raise AssertionError("Accepted a stale Featured selection")
    restored = publish_featured(date, {}, base=published.revision, remove=[paper.name])
    assert restored.revision == base and Day.current(date).interested == [original]
    assert len(Day.history(date)) == 2
    assert glossary.references(paper) == {key: ref.context for key, ref in original.terms.items()}
    print("Verified pinned draft, original briefing, stale selection and restoring Interested")

    extra = next(item for item in json.loads((FIXTURES / "glossary.json").read_bytes()) if item["id"] == "opd")
    term = glossary.Term.model_validate(extra)
    mention = glossary.Mention(
        candidate=glossary.Definition.model_validate(term.model_dump(exclude={"id", "related_to"}))
    )
    with_term = featured.model_copy(update={"terms": {**featured.terms, term.id: mention}})
    work = replace(result, note=with_term)
    path = save_featured(work)
    additions = {paper.name: path.name}
    before = glossary.snapshot()
    with patch("axv2.glossary.collect", side_effect=RuntimeError("Glossary failed")):
        try:
            publish_featured(date, additions, base=base)
        except RuntimeError as exc:
            assert str(exc) == "Glossary failed"
        else:
            raise AssertionError("Published an unresolved draft")
    assert Day.current(date).base_revision == base and glossary.snapshot() == before
    assert load_featured(paper, path.name, library_dir()) == work
    review = glossary.Review(
        new_terms=(term,),
        decisions={paper.name: {term.id: glossary.Reference(id=term.id, context=None)}},
        relations=((term.id, "opsd"),),
    )
    resolved = review.resolve([with_term], before)
    with patch("axv2.glossary.collect", return_value=resolved) as collect:
        updated = publish_featured(date, additions, base=base)
        collect.assert_called_once_with([with_term], snapshot=before)
    assert term.id in glossary.references(paper)
    assert not (Day.current(date).featured[0].terms[term.id].candidate)
    returned = publish_featured(date, {}, base=updated.revision, remove=[paper.name])
    assert returned.revision == base and not Day.current(date).diff(day)
    assert glossary.get(term.id).name == term.name and term.id not in glossary.references(paper)
    assert not list((home / "library" / "objects").rglob("feature.json"))
    print("Verified glossary failure isolation, publication retry and removal of Featured-only relations")

    database = home / "library" / "library.sqlite"
    with sqlite3.connect(database) as db:
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert db.execute("SELECT COUNT(*) FROM publications").fetchone() == (1,)
        assert db.execute("SELECT COUNT(*) FROM day_versions").fetchone() == (3,)
    (path / "note.md").write_text((saved / "note.md").read_text() + original.body)
    try:
        publish_featured(date, additions, base=base)
    except ValueError as error:
        assert "Invalid Featured draft" in str(error)
    else:
        raise AssertionError("Published a draft modified after selection")
    assert Day.current(date).base_revision == base
    print("Verified draft integrity and publication history")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        patch.dict(
            os.environ,
            {
                "HOME": directory,
                "PREFECT_HOME": directory,
                "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
                "PREFECT_LOGGING_LEVEL": "WARNING",
                "AXV_LIBRARY": str(Path(directory) / "library"),
                "AXV2_OFFLINE": "1",
                "PATH": os.environ["PATH"],
            },
            clear=True,
        ),
    ):
        smoke(Path(directory))
