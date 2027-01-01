import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def smoke(saved: Path, tmp: Path):
    from axv2 import Model, ReadingPaper, ReadingTaskConfig, Skill, glossary, reading, revalidate_reading

    inputs = json.loads((saved / "inputs.json").read_text())
    papers = [ReadingPaper.model_validate(p) for p in inputs["papers"]]
    configs = {}
    for kind, data in inputs["configs"].items():
        if isinstance(data["model"], str):
            primary = Model(data.pop("runtime", "claude-code"), data["model"])
            reader = data.pop("reviewer", None)
            data["model"] = primary.with_roles(reader=reader) if reader else primary
        configs[kind] = ReadingTaskConfig.model_validate(data)
    snapshot = glossary.Snapshot.model_validate(inputs["snapshot"])
    expected = json.loads((saved / "notes.json").read_text())

    def replay(folder, skill, model, timeout, **options):
        source = saved / "sessions" / model.name
        assert Skill.load(source / "skill") == skill
        for path in folder.rglob("*"):
            if path.is_file():
                assert path.read_bytes() == (source / path.relative_to(folder)).read_bytes(), path.relative_to(folder)
        shutil.copytree(source / "notes", folder / "notes", dirs_exist_ok=True)

    with patch("axv2.writing.flow.run_agent", replay):
        written = reading(papers, skim=configs["skim"], interested=configs["interested"], snapshot=snapshot)
        assert [n.model_dump(mode="json") for n in written.notes] == expected
        assert glossary.prepare(written.notes, snapshot)

    with patch("axv2.writing.flow.run_agent", side_effect=AssertionError("Expected cached notes")):
        again = reading(written.papers, skim=configs["skim"], interested=configs["interested"], snapshot=snapshot)
        for entry in again:
            folder = entry.export(tmp / entry.note.paper.name)
            original = saved / entry.note.paper.name
            for path in original.rglob("*"):
                if path.is_file():
                    assert path.read_bytes() == (folder / path.relative_to(original)).read_bytes()
    interested = [paper for paper in papers if paper.kind == "interested"]
    with patch("axv2.writing.flow.run_agent", side_effect=replay) as agent:
        refreshed = reading(interested, interested=configs["interested"], snapshot=snapshot, force=True)
        assert agent.called
    with patch("axv2.writing.flow.run_agent", side_effect=AssertionError("Expected refreshed notes")):
        assert reading(interested, interested=configs["interested"], snapshot=snapshot).notes == refreshed.notes

    def damaged(folder, *args, **kwargs):
        replay(folder, *args, **kwargs)
        note = folder / "notes" / interested[0].id / "note.md"
        note.write_text(note.read_text().removeprefix("# "))

    with patch("axv2.writing.flow.run_agent", damaged):
        try:
            reading(interested, interested=configs["interested"], snapshot=snapshot, force=True)
        except RuntimeError as error:
            assert "Expected # title" in str(error)
        else:
            raise AssertionError("Accepted a missing title marker")
    (manifest,) = (tmp / ".cache/axv/failures").glob("*/reading-*/batch.json")
    saved_batch = manifest.parent
    try:
        revalidate_reading(saved_batch)
    except ValueError as error:
        assert "Expected # title" in str(error)
    else:
        raise AssertionError("Accepted the uncorrected file")
    note = saved_batch / "notes" / interested[0].id / "note.md"
    note.write_text("# " + note.read_text())
    assert revalidate_reading(saved_batch) == refreshed.results
    print(f"Restored {len(again)} notes with original figures and reviews")


if __name__ == "__main__":
    saved = Path(sys.argv[1]).resolve()
    with TemporaryDirectory() as home:
        base = Path(home)
        from paper_cache import partition

        partition(shutil.copytree(saved / "cache", base / "papers"))
        with patch.dict(
            os.environ,
            {
                "HOME": home,
                "PREFECT_HOME": home,
                "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
                "PREFECT_LOGGING_LEVEL": "WARNING",
                "AXV2_PAPERS_DIR": str(base / "papers"),
                "AXV2_OFFLINE": "1",
                "PATH": os.environ["PATH"],
            },
            clear=True,
        ):
            smoke(saved, base)
