import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch


def smoke(saved: Path):
    from axv2 import Note, Skill, write_briefing
    from axv2.briefing import check

    data = json.loads((saved / "inputs.json").read_text())
    notes = [Note.model_validate(row) for row in data["notes"]]
    original = Skill.load(saved / "interested" / "skill")

    both_started = Barrier(2, timeout=15)

    def replay(folder, skill, model, timeout, *, expect):
        assert expect == ["briefing.md"]
        kind = (folder / "notes.md").read_text().splitlines()[0].removeprefix("# ").lower()
        session = saved / kind
        assert model.name == data["model"] and skill == Skill.load(session / "skill")
        for path in folder.rglob("*"):
            if path.is_file():
                assert path.read_bytes() == (session / path.relative_to(folder)).read_bytes()
        both_started.wait()
        shutil.copyfile(session / "briefing.md", folder / "briefing.md")

    with patch("axv2.briefing.run_agent", replay):
        result = write_briefing(notes, skill=original, model=data["model"])
        assert result.interested and result.skim
        assert result.markdown() == (saved / "briefing.md").read_text().strip()

    with patch("axv2.briefing.run_agent", side_effect=AssertionError("Expected cached section")):
        subset = [n for n in reversed(notes) if n.kind == "skim"]
        skim = write_briefing(subset, skill=original, model=data["model"], timeout=300)
        assert skim.interested is None and skim.skim == result.skim
        assert skim.markdown() == (saved / "skim" / "briefing.md").read_text().strip()

    try:
        check(saved / "interested", {f"notes/{n.paper.name}.md" for n in notes if n.kind == "skim"})
    except ValueError as error:
        assert result.interested.papers[0].name in str(error)
    else:
        raise AssertionError("Accepted a citation from the wrong section")
    print("Replayed both sections, reused Skim and rejected cross-section citations")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as home,
        patch.dict(
            os.environ,
            {
                "HOME": home,
                "PREFECT_HOME": home,
                "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
                "PREFECT_LOGGING_LEVEL": "WARNING",
                "AXV2_OFFLINE": "1",
                "PATH": os.environ["PATH"],
            },
            clear=True,
        ),
    ):
        smoke(Path(sys.argv[1]).resolve())
