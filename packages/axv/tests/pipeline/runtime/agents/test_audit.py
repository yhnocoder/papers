from pathlib import Path

import pytest
from support.edits import rows_in, rows_written, strings_edited

from axv.pipeline.runtime.agents.audit import outside

FIXTURES = Path(__file__).parents[3] / "fixtures" / "pipeline" / "runtime" / "agents"
RAW = FIXTURES / "tool-uses.raw.jsonl"


def audited(tmp_path, *changes, raw_log=RAW):
    chunk = tmp_path / "run" / "chunks" / "01"
    chunk.mkdir(parents=True)
    events = strings_edited(rows_in(raw_log), "<chunk>", str(chunk))
    for old, new in changes:
        events = strings_edited(events, old, new, 1)
    raw = tmp_path / "01.1.raw.jsonl"
    rows_written(raw, events)
    return outside(chunk, raw)


def test_a_real_session_that_kept_to_its_folder_is_clean(tmp_path):
    assert audited(tmp_path) == []


@pytest.mark.parametrize("name", ["main-text-globs.raw.jsonl", "main-text-pdf.raw.jsonl"])
def test_wildcards_inside_the_folder_are_not_taken_for_paths_outside_it(tmp_path, name):
    assert audited(tmp_path, raw_log=FIXTURES / name) == []


def test_what_a_quoted_heredoc_writes_is_not_taken_for_paths(tmp_path):
    assert audited(tmp_path, raw_log=FIXTURES / "main-text-heredoc.raw.jsonl") == []


def test_an_unquoted_heredoc_is_still_audited_since_the_shell_expands_it(tmp_path):
    expanding = ("cat >> judged.jsonl <<'EOF'", "cat >> judged.jsonl <<EOF")
    assert "Bash: /5.19\N{MULTIPLICATION SIGN}，LlamaGen-XL" in audited(tmp_path, expanding, raw_log=FIXTURES / "main-text-heredoc.raw.jsonl")


def test_a_command_after_a_quoted_heredoc_ends_is_still_audited(tmp_path):
    ended = ("\nEOF", "\nEOF\ncat /etc/hosts")
    assert audited(tmp_path, ended, raw_log=FIXTURES / "main-text-heredoc.raw.jsonl") == ["Bash: /etc/hosts"]


@pytest.mark.parametrize(
    ("change", "found"),
    [
        (("/.skills/recall/guideline.md", "/../../guideline.md"), "Read: {chunk}/../../guideline.md"),
        (("cat .skills/recall/SKILL.md;", "cat /etc/hosts;"), "Bash: /etc/hosts"),
        (("cat .skills/recall/SKILL.md;", "cat ../02/judged.jsonl;"), "Bash: .."),
        (("cat .skills/recall/SKILL.md;", "cat /etc/*/hosts;"), "Bash: /etc/*/hosts"),
    ],
)
def test_a_path_outside_the_folder_is_named(tmp_path, change, found):
    chunk = tmp_path / "run" / "chunks" / "01"
    assert audited(tmp_path, change) == [found.format(chunk=chunk)]
