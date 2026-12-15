from pathlib import Path

import pytest

from axv.recall.audit import outside

FIXTURES = Path(__file__).parent.parent / "fixtures" / "recall"
RAW = FIXTURES / "tool-uses.raw.jsonl"


def audited(tmp_path, *changes, raw_log=RAW):
    chunk = tmp_path / "run" / "chunks" / "01"
    chunk.mkdir(parents=True)
    text = raw_log.read_text().replace("<chunk>", str(chunk))
    for old, new in changes:
        assert old in text
        text = text.replace(old, new, 1)
    raw = tmp_path / "01.1.raw.jsonl"
    raw.write_text(text)
    return outside(chunk, raw)


def test_a_real_session_that_kept_to_its_folder_is_clean(tmp_path):
    assert audited(tmp_path) == []


@pytest.mark.parametrize("name", ["main-text-globs.raw.jsonl", "main-text-pdf.raw.jsonl"])
def test_wildcards_inside_the_folder_are_not_taken_for_paths_outside_it(tmp_path, name):
    assert audited(tmp_path, raw_log=FIXTURES / name) == []


@pytest.mark.parametrize(
    ("change", "found"),
    [
        (("/.skills/recall/guideline.md", "/../../guideline.md"), "Read: {chunk}/../../guideline.md"),
        (('"cat .skills/recall/SKILL.md;', '"cat /etc/hosts;'), "Bash: /etc/hosts"),
        (('"cat .skills/recall/SKILL.md;', '"cat ../02/judged.jsonl;'), "Bash: .."),
        (('"cat .skills/recall/SKILL.md;', '"cat /etc/*/hosts;'), "Bash: /etc/*/hosts"),
    ],
)
def test_a_path_outside_the_folder_is_named(tmp_path, change, found):
    chunk = tmp_path / "run" / "chunks" / "01"
    assert audited(tmp_path, change) == [found.format(chunk=chunk)]
