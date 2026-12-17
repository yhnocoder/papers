import re
from pathlib import Path

from axv.pipeline.recall.main_text import readable_lines

LONG_LINES = (Path(__file__).parents[2] / "fixtures" / "pipeline" / "recall" / "long-lines.md").read_text()
READ_LINE_LIMIT = 2000


def test_lines_too_long_for_the_read_tool_are_broken_at_spaces_and_nothing_else_changes():
    assert max(map(len, LONG_LINES.splitlines())) > READ_LINE_LIMIT
    broken = readable_lines(LONG_LINES)
    assert max(map(len, broken.splitlines())) <= READ_LINE_LIMIT
    assert re.sub(r"\s", "", broken) == re.sub(r"\s", "", LONG_LINES)
    assert broken.split() == LONG_LINES.split()
    assert readable_lines(broken) == broken
