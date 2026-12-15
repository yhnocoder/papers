from pathlib import Path

import pytest

from axv.recall.audit import outside

RAW = Path(__file__).parent.parent / "fixtures" / "recall" / "tool-uses.raw.jsonl"


def audited(tmp_path, *changes):
    chunk = tmp_path / "run" / "chunks" / "01"
    chunk.mkdir(parents=True)
    text = RAW.read_text().replace("<chunk>", str(chunk))
    for old, new in changes:
        assert old in text
        text = text.replace(old, new, 1)
    raw = tmp_path / "01.1.raw.jsonl"
    raw.write_text(text)
    return outside(chunk, raw)


def test_a_real_session_that_kept_to_its_folder_is_clean(tmp_path):
    assert audited(tmp_path) == []


@pytest.mark.parametrize(
    ("change", "found"),
    [
        (("/.skills/recall/guideline.md", "/../../guideline.md"), "Read: {chunk}/../../guideline.md"),
        (('"cat .skills/recall/SKILL.md;', '"cat /etc/hosts;'), "Bash: /etc/hosts"),
        (('"cat .skills/recall/SKILL.md;', '"cat ../02/judged.jsonl;'), "Bash: .."),
    ],
)
def test_a_path_outside_the_folder_is_named(tmp_path, change, found):
    chunk = tmp_path / "run" / "chunks" / "01"
    assert audited(tmp_path, change) == [found.format(chunk=chunk)]
