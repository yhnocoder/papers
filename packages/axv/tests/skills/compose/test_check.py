import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axv.pipeline.runtime.agents.skills import CHECK, SKILLS, keep_skill, packaged_instructions

COMPOSE, READING = "compose", "reading"
SAVED = Path(__file__).parents[2] / "fixtures" / "pipeline" / "compose"
FEATURED = ("2612.16829", "2612.17319")
RELATED = ("2612.16382", "2612.16666", "2612.16786", "2612.17343")
KNOWN = {
    "id": "on-policy-self-distillation",
    "term": "On-policy self-distillation",
    "en": "On-Policy Self-Distillation (OPSD)",
    "def": "老师和学生是同一个模型。",
}


def coined():
    runs = SAVED / "data" / "reading" / "runs" / "date-2026-12-10"
    rows = [json.loads(line) for run in ("20261217T144636Z", "20261218T112856Z") for line in (runs / run / "reading" / "notes.jsonl").read_text().splitlines()]
    return [term | {"paper": row["id"]} for row in rows for term in row["terms"]]


def kept(tmp_path, name):
    skill = tmp_path / name
    keep_skill(COMPOSE, name, skill, None, packaged_instructions(COMPOSE, name))
    shutil.copy(SKILLS / READING / "note.py", skill / "note.py")
    return skill


@pytest.fixture
def chunk(tmp_path):
    skill = kept(tmp_path, "editing")
    folder = tmp_path / "chunk"
    (folder / "guides").mkdir(parents=True)
    asked = {"id": "editing", "guides": {"featured": [{"id": paper} for paper in FEATURED]}, "terms": coined()}
    (folder / "papers.jsonl").write_text(json.dumps(asked, ensure_ascii=False) + "\n")
    (folder / "glossary.json").write_text(json.dumps({"terms": [KNOWN]}, ensure_ascii=False))
    (folder / "guides" / "featured.md").write_text((SAVED / "answers" / "guides" / "featured.md").read_text())
    judged({"id": "editing", "same": []}, folder)
    return skill, folder


def judged(row, folder):
    (folder / "judged.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n")


def checked(chunk, *arguments):
    skill, folder = chunk
    finished = subprocess.run([sys.executable, "-B", str(skill / CHECK), *(arguments or [str(folder)])], capture_output=True, text=True, check=False)  # noqa: S603
    return finished.returncode, finished.stdout + finished.stderr


def guide(chunk):
    return chunk[1] / "guides" / "featured.md"


def test_a_guide_the_agent_wrote_passes(chunk):
    assert checked(chunk) == (0, "合格\n")


def test_a_guide_names_only_papers_of_its_own_tier_and_always_with_words(chunk):
    text = guide(chunk).read_text()
    guide(chunk).write_text(text + "\n另外，[[@2612.15723|一篇 Interested]] 和 [[@2612.17319]] 也值得一看。\n")
    code, output = checked(chunk)
    assert code == 1
    assert "[[@2612.15723]] 不是这一版的论文" in output
    assert "[[@2612.17319]] 没有显示文字" in output


def test_a_guide_has_no_heading_picture_or_html(chunk):
    guide(chunk).write_text("## 今日\n\n![图](figures/a.png)\n\n<b>粗</b>\n" + guide(chunk).read_text())
    code, output = checked(chunk)
    assert code == 1
    assert "第 1 行是标题" in output
    assert "导读不放图" in output
    assert "第 5 行有 HTML 标签" in output


def test_a_merge_keeps_the_glossary_id_and_merges_away_the_new_one(chunk):
    judged({"id": "editing", "same": [{"terms": ["opsd", "on-policy-self-distillation"], "keep": "opsd", "better": None}]}, chunk[1])
    code, output = checked(chunk)
    assert code == 1
    assert "有术语表已有的 on-policy-self-distillation，keep 要写它" in output
    good = {"terms": ["opsd", "on-policy-self-distillation"], "keep": "on-policy-self-distillation", "better": "opsd"}
    judged({"id": "editing", "same": [good]}, chunk[1])
    guide(chunk).write_text(guide(chunk).read_text() + "\n两篇都用到 [[opsd|OPSD]]。\n")
    code, output = checked(chunk)
    assert code == 1
    assert "[[opsd]] 既不在术语表里，也不是今天合并后留下的术语" in output


def test_glossary_terms_are_not_merged_with_each_other(chunk):
    (chunk[1] / "glossary.json").write_text(json.dumps({"terms": [KNOWN, KNOWN | {"id": "self-distillation"}]}, ensure_ascii=False))
    judged({"id": "editing", "same": [{"terms": ["self-distillation", "on-policy-self-distillation"], "keep": "self-distillation", "better": None}]}, chunk[1])
    code, output = checked(chunk)
    assert code == 1
    assert "没有今天新起的术语" in output


def test_every_guide_asked_for_is_written(chunk):
    guide(chunk).unlink()
    assert checked(chunk) == (1, "还没有 guides/featured.md\n")


def test_every_featured_paper_is_named_and_only_the_guides_asked_for_are_written(chunk):
    text = guide(chunk).read_text()
    guide(chunk).write_text(text.split("\n\n")[0] + "\n")
    (chunk[1] / "guides" / "related.md").write_text("今天的 Related。\n")
    code, output = checked(chunk)
    assert code == 1
    assert "guides/featured.md 没有写到 2612.17319" in output
    assert "guides/related.md 不是这一次要写的导读" in output


def test_a_guide_has_no_list_or_formula(chunk):
    guide(chunk).write_text(guide(chunk).read_text() + "\n- 一条\n\n两者差 $\\Delta$ 个点。\n")
    code, output = checked(chunk)
    assert code == 1
    assert "是列表" in output
    assert "有公式 $\\Delta$" in output


@pytest.mark.parametrize("name", ["editing", "related", "abstracts"])
def test_the_packaged_instructions_pass_on_their_own(tmp_path, name):
    instructions = packaged_instructions(COMPOSE, name)
    assert checked((kept(tmp_path, name), None), "--guideline", str(instructions)) == (0, "合格\n")


@pytest.fixture
def related(tmp_path):
    skill = kept(tmp_path, "related")
    folder = tmp_path / "related-chunk"
    (folder / "guides").mkdir(parents=True)
    asked = {"id": "related", "papers": [{"id": paper} for paper in RELATED]}
    (folder / "papers.jsonl").write_text(json.dumps(asked, ensure_ascii=False) + "\n")
    (folder / "glossary.json").write_text(json.dumps({"terms": [KNOWN]}, ensure_ascii=False))
    (folder / "guides" / "related.md").write_text((SAVED / "answers" / "guides" / "related.md").read_text())
    judged({"id": "related"}, folder)
    return skill, folder


def test_the_related_guide_the_agent_wrote_passes(related):
    assert checked(related) == (0, "合格\n")


def test_the_related_guide_names_only_related_papers_and_marks_only_glossary_terms(related):
    path = related[1] / "guides" / "related.md"
    path.write_text(path.read_text() + "\n[[@2612.16829|rubric 奖励]]用到 [[opsd|OPSD]] 和 [[on-policy-self-distillation|自蒸馏]]。\n")
    code, output = checked(related)
    assert code == 1
    assert "[[@2612.16829]] 不是这一版的论文" in output
    assert "[[opsd]] 不在术语表里" in output
    assert "on-policy-self-distillation" not in output


def test_the_related_guide_has_no_heading_list_picture_formula_or_html(related):
    path = related[1] / "guides" / "related.md"
    path.write_text("# 今日\n\n1. 一条\n\n![图](a.png)\n\n$x$ 和 <b>粗</b>\n")
    code, output = checked(related)
    assert code == 1
    for problem in ("第 1 行是标题", "第 3 行是列表", "导读不放图", "有公式 $x$", "第 7 行有 HTML 标签"):
        assert problem in output


def test_the_related_guide_must_be_written(related):
    (related[1] / "guides" / "related.md").unlink()
    assert checked(related) == (1, "还没有 guides/related.md\n")
