import json
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from support.edits import edited

from axv.pipeline.runtime.agents.skills import keep_skill, packaged_instructions, packaged_taste

READING = "reading"
DRAFTED = Path(__file__).parents[2] / "fixtures" / "skills" / "reading" / "2612.17319"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
FIGURE_SOURCE = re.compile(r"!\[[^\]]*\]\(([^)\s]*)\)")
DRAWN_WIDTH = 900
WIDEST = 2400
PAPER_PNG = "https://arxiv.org/html/2612.17319v1/qwen3_fig3_v3.png"


@pytest.fixture
def chunk(tmp_path):
    folder = tmp_path / "chunk"
    shutil.copytree(DRAFTED, folder)
    keep_skill(READING, "featured", folder / ".skills" / READING, packaged_taste(READING), packaged_instructions(READING, "featured"))
    return folder


def prepared(chunk):
    finished = subprocess.run([sys.executable, "-B", ".skills/reading/reader.py"], cwd=chunk, capture_output=True, text=True, check=False)
    return finished.returncode, finished.stdout, finished.stderr


def draft_of(chunk):
    return (chunk / "drafts" / "draft.md").read_text()


def test_the_reader_gets_the_draft_its_figures_as_pictures_and_every_marked_term(chunk):
    (chunk / "reader" / "figures").mkdir(parents=True)
    (chunk / "reader" / "figures" / "stale.png").write_bytes(PNG_SIGNATURE)
    code, stdout, _ = prepared(chunk)
    assert code == 0
    assert stdout == f"工作目录是 {chunk.resolve()}，下面的路径都相对于它。读 .skills/reading/reader.md，按它试读 reader/ 里的笔记。\n"
    draft = draft_of(chunk)
    reader = chunk / "reader"
    shown = FIGURE_SOURCE.findall((reader / "note.md").read_text())
    assert len(shown) == len(FIGURE_SOURCE.findall(draft)) == 4
    assert {Path(source).name for source in shown} == {
        "opsd_mechanism.svg.png",
        "qwen3_aime24_zebra_merged_rclen_v2.svg.png",
        "qwen3_fig5_pvi_elasticity_pvit.svg.png",
        "qwen3_not_stopping_early.svg.png",
    }
    assert all((reader / source).read_bytes().startswith(PNG_SIGNATURE) for source in shown)
    widths = {Path(source).name: struct.unpack(">I", (reader / source).read_bytes()[16:20])[0] for source in shown}
    assert (widths["opsd_mechanism.svg.png"], widths["qwen3_aime24_zebra_merged_rclen_v2.svg.png"]) == (2 * DRAWN_WIDTH, WIDEST)
    assert sorted(path.name for path in (reader / "figures").iterdir()) == sorted(Path(source).name for source in shown)
    assert FIGURE_SOURCE.sub("", (reader / "note.md").read_text()) == FIGURE_SOURCE.sub("", draft)
    new_terms = json.loads((chunk / "judged.jsonl").read_text())["terms"]
    marked = list(dict.fromkeys(re.findall(r"\[\[([^\]|]+)", draft)))
    assert json.loads((reader / "terms.json").read_text()) == [next(term for term in new_terms if term["id"] == mark) for mark in marked]


def test_a_picture_the_paper_already_has_as_png_is_given_as_it_is_and_glossary_terms_come_from_the_glossary(chunk):
    draft = draft_of(chunk)
    first = FIGURE_SOURCE.findall(draft)[1]
    (chunk / "drafts" / "draft.md").write_text(edited(draft, first, PAPER_PNG))
    row = json.loads((chunk / "judged.jsonl").read_text())
    (chunk / "glossary.json").write_text(json.dumps({"terms": row["terms"][:1]}, ensure_ascii=False))
    (chunk / "judged.jsonl").write_text(json.dumps(row | {"terms": row["terms"][1:]}, ensure_ascii=False) + "\n")
    assert prepared(chunk)[0] == 0
    given = chunk / "reader" / "figures" / "qwen3_fig3_v3.png"
    assert given.read_bytes() == (chunk / "papers" / "2612.17319" / "figures" / "qwen3_fig3_v3.png").read_bytes()
    assert {term["id"] for term in json.loads((chunk / "reader" / "terms.json").read_text())} == {term["id"] for term in row["terms"]}


@pytest.mark.parametrize(
    ("spoil", "complaint"),
    [
        (lambda chunk: (chunk / "drafts" / "draft.md").write_text(draft_of(chunk).split("\n", 1)[1]), "drafts/draft.md 的第一行要是「# 标题」"),
        (lambda chunk: (chunk / "figures" / "opsd_mechanism.svg").unlink(), "（figures/opsd_mechanism.svg）找不到文件 figures/opsd_mechanism.svg"),
        (lambda chunk: (chunk / "judged.jsonl").unlink(), "[[on-policy-self-distillation]]"),
        (lambda chunk: (chunk / "drafts" / "draft.md").write_text(edited(draft_of(chunk), "rclen_v2.svg", "rclen_v3.svg")), "不是 papers.md 列出的图"),
    ],
)
def test_a_draft_that_cannot_be_given_to_the_reader_is_named_and_leaves_no_reader_folder(chunk, spoil, complaint):
    (chunk / "reader").mkdir()
    spoil(chunk)
    code, _, stderr = prepared(chunk)
    assert code == 1
    assert complaint in stderr
    assert not (chunk / "reader").exists()
