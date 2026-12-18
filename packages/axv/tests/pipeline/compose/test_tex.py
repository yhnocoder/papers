import json
from pathlib import Path

import pytest

from axv.pipeline.compose.tex import unicode_of

SAMPLES = Path(__file__).parents[2] / "fixtures" / "pipeline" / "compose" / "authors" / "tex.jsonl"


@pytest.mark.parametrize("sample", [json.loads(line) for line in SAMPLES.read_text().splitlines()], ids=lambda sample: sample["id"])
def test_the_tex_escapes_arxiv_keeps_in_author_lines_become_the_letters_they_stand_for(sample):
    assert unicode_of(sample["authors"]) == sample["unicode"]
