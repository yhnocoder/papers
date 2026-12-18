import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axv.pipeline.runtime.agents.skills import CHECK, keep_skill, packaged_instructions, packaged_taste

READING = "reading"
FIXTURES = Path(__file__).parents[2] / "fixtures"
WRITTEN = FIXTURES / "pipeline" / "reading"
SAVED_SVG = FIXTURES / "papers" / "2606.06477v1" / "figures" / "ODE.svg"
INTERESTED, FEATURED = "2612.16928", "2612.16829"
TIERS = {INTERESTED: "interested", FEATURED: "featured"}


def checked(skill, *arguments):
    finished = subprocess.run([sys.executable, "-B", str(skill / CHECK), *map(str, arguments)], capture_output=True, text=True, check=False)  # noqa: S603
    return finished.returncode, finished.stdout + finished.stderr


def kept(tmp_path, paper):
    skill = tmp_path / "skill"
    keep_skill(READING, TIERS[paper], skill, packaged_taste(READING), packaged_instructions(READING, TIERS[paper]))
    return skill


def chunk_of(tmp_path, paper):
    chunk = tmp_path / "chunk"
    shutil.copytree(WRITTEN / paper, chunk)
    shutil.copy(WRITTEN / "glossary.json", chunk / "glossary.json")
    for figure in json.loads((chunk / "papers.jsonl").read_text())["figures"]:
        offered = chunk / figure["file"]
        offered.parent.mkdir(parents=True, exist_ok=True)
        offered.touch()
        Path(f"{offered}.png").touch()
    return chunk


def note_of(chunk):
    return (chunk / "note.md").read_text()


def changed_note(chunk, change):
    (chunk / "note.md").write_text(change(note_of(chunk)))


@pytest.mark.parametrize("paper", [INTERESTED, FEATURED])
def test_the_note_of_a_real_agent_passes_and_so_do_the_packaged_instructions(tmp_path, paper):
    skill = kept(tmp_path, paper)
    assert checked(skill, chunk_of(tmp_path, paper)) == (0, "合格\n")
    assert checked(skill, "--guideline", packaged_taste(READING), packaged_instructions(READING, TIERS[paper])) == (0, "合格\n")


PVI_IN_2612_17319 = r"$$\textsc{pvi}(c\to y^{*}\mid x)=\log_{2}p_{\textsc{base}}(y^{*}\mid x,c,z_{c})-\log_{2}p_{\textsc{base}}(y^{*}\mid x,z_{\emptyset})$$"


def first_figure_line(note):
    return next(line for line in note.splitlines() if line.startswith("!["))


@pytest.mark.parametrize(
    ("paper", "change", "complaint"),
    [
        (INTERESTED, lambda note: note + "\n" + first_figure_line(note) + "\n", "Interested 配图 最多 1 张，note.md 现在有 2 张"),
        (INTERESTED, lambda note: note.replace("快 1.4 倍。", "快 $1.4\\times$。"), "Interested 不用公式，note.md 里有 1 处"),
        (INTERESTED, lambda note: note.replace("[[nvfp4|NVFP4]]", "[[fp4-format|NVFP4]]"), "[[fp4-format]] 既不在术语表里，也不在 judged.jsonl 的 terms 里"),
        (INTERESTED, lambda note: note.replace("layouts.svg)", "layouts_v2.svg)"), "不是 papers.md 列出的图"),
        (INTERESTED, lambda note: note.replace("](https://arxiv.org/html/2612.16928v1/layouts.svg)", "](figures/layouts.svg)"), "Interested 只用论文自己的图"),
        (INTERESTED, lambda note: note.split("\n", 1)[1], "note.md 的第一行要是「# 标题」"),
        (
            FEATURED,
            lambda note: "\n".join(line for line in note.splitlines() if not line.startswith("![")) + "\n",
            "Featured 配图 2 到 4 张，note.md 现在有 0 张",
        ),
        (FEATURED, lambda note: re.sub(r"!\[[^\]]*\]", "![]", note, count=1), "没有图注"),
    ],
)
def test_each_kind_of_broken_note_is_named(tmp_path, paper, change, complaint):
    chunk = chunk_of(tmp_path, paper)
    changed_note(chunk, change)
    code, output = checked(kept(tmp_path, paper), chunk)
    assert code == 1
    assert complaint in output


def test_an_arxiv_svg_in_the_note_must_have_been_rendered_to_be_seen(tmp_path):
    chunk = chunk_of(tmp_path, INTERESTED)
    (chunk / "papers" / INTERESTED / "figures" / "layouts.svg.png").unlink()
    code, output = checked(kept(tmp_path, INTERESTED), chunk)
    assert code == 1
    assert "是 SVG，还没有渲染成 PNG 亲眼看过：运行 python3 .skills/reading/render.py papers/2612.16928/figures/layouts.svg" in output


def test_a_drawn_svg_must_exist_have_no_chinese_and_be_rendered_again_after_each_change(tmp_path):
    chunk = chunk_of(tmp_path, FEATURED)
    figure = first_figure_line(note_of(chunk))
    changed_note(chunk, lambda note: note.replace(figure, figure.split("](")[0] + "](figures/scheme.svg)"))
    skill = kept(tmp_path, FEATURED)
    assert "自己画的图要是 figures/ 下的 SVG 文件，这个文件不存在" in checked(skill, chunk)[1]
    (chunk / "figures").mkdir()
    shutil.copy(SAVED_SVG, chunk / "figures" / "scheme.svg")
    subprocess.run([sys.executable, str(skill / "render.py"), "figures/scheme.svg"], cwd=chunk, check=True)  # noqa: S603
    changed_note(chunk, lambda note: note.replace("\n\n奖励的形式", "\n\n## 奖励只看测试是否通过\n\n奖励的形式"))
    assert checked(skill, chunk) == (0, "合格\n")
    svg = (chunk / "figures" / "scheme.svg").read_text()
    (chunk / "figures" / "scheme.svg").write_text(svg.replace("</svg>", "<text>注意力</text></svg>"))
    subprocess.run([sys.executable, str(skill / "render.py"), "figures/scheme.svg"], cwd=chunk, check=True)  # noqa: S603
    assert "的 SVG 里有中文；图里的文字一律用英文" in checked(skill, chunk)[1]
    later = (chunk / "figures" / "scheme.svg.png").stat().st_mtime + 10
    os.utime(chunk / "figures" / "scheme.svg", (later, later))
    assert "画完或改过之后还没有渲染成 PNG 亲眼看过" in checked(skill, chunk)[1]


def test_new_terms_must_be_new_to_the_glossary_and_marked_in_the_note(tmp_path):
    chunk = chunk_of(tmp_path, INTERESTED)
    row = json.loads((chunk / "judged.jsonl").read_text())
    known = {"id": "nvfp4", "term": "NVFP4", "en": "NVFP4", "def": "四位浮点格式。"}
    (chunk / "judged.jsonl").write_text(json.dumps(row | {"terms": [*row["terms"], known]}, ensure_ascii=False) + "\n")
    code, output = checked(kept(tmp_path, INTERESTED), chunk)
    assert code == 1
    assert "terms 里的 nvfp4 术语表已经有了" in output
    changed_note(chunk, lambda note: note.replace("[[contraction-dimension|累加维]]", "累加维"))
    (chunk / "judged.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n")
    assert "terms 里的 contraction-dimension 在正文里没有标出" in checked(kept(tmp_path / "again", INTERESTED), chunk)[1]


def test_a_term_without_its_explanation_or_a_note_without_its_draft_is_named(tmp_path):
    chunk = chunk_of(tmp_path, INTERESTED)
    row = json.loads((chunk / "judged.jsonl").read_text())
    (chunk / "judged.jsonl").write_text(json.dumps(row | {"terms": [{k: v for k, v in row["terms"][0].items() if k != "def"}]}, ensure_ascii=False) + "\n")
    (chunk / "drafts" / "draft.md").unlink()
    (chunk / "drafts" / "reader-report.md").unlink()
    code, output = checked(kept(tmp_path, INTERESTED), chunk)
    assert code == 1
    assert "terms.0.def：Field required" in output
    assert "还没有 drafts/draft.md" in output
    assert "还没有 drafts/reader-report.md" in output


def test_an_arxiv_svg_measured_in_points_renders_to_a_png(tmp_path):
    shutil.copy(SAVED_SVG, tmp_path / "ODE.svg")
    assert SAVED_SVG.read_text().split("<svg", 1)[1].split(">", 1)[0].count('pt"') >= 2
    skill = kept(tmp_path, FEATURED)
    subprocess.run([sys.executable, str(skill / "render.py"), "ODE.svg"], cwd=tmp_path, check=True, capture_output=True)  # noqa: S603
    assert (tmp_path / "ODE.svg.png").read_bytes().startswith(b"\x89PNG")


def test_with_an_empty_glossary_every_marked_term_is_a_new_term(tmp_path):
    chunk = chunk_of(tmp_path, INTERESTED)
    skill = kept(tmp_path, INTERESTED)
    known = json.loads((chunk / "glossary.json").read_text())["terms"]
    (chunk / "glossary.json").write_text(json.dumps({"terms": []}))
    code, output = checked(skill, chunk)
    assert code == 1
    assert "[[nvfp4]] 既不在术语表里，也不在 judged.jsonl 的 terms 里" in output
    row = json.loads((chunk / "judged.jsonl").read_text())
    marked = set(re.findall(r"\[\[([^\]|]+)", note_of(chunk)))
    declared = [*row["terms"], *(term for term in known if term["id"] in marked)]
    (chunk / "judged.jsonl").write_text(json.dumps(row | {"terms": declared}, ensure_ascii=False) + "\n")
    assert checked(skill, chunk) == (0, "合格\n")


def test_a_formula_that_katex_cannot_render_is_named_until_rewritten(tmp_path):
    chunk = chunk_of(tmp_path, FEATURED)
    skill = kept(tmp_path, FEATURED)
    changed_note(chunk, lambda note: note.replace("\n\n奖励的形式", f"\n\n{PVI_IN_2612_17319}\n\n奖励的形式"))
    code, output = checked(skill, chunk)
    assert code == 1
    assert "KaTeX 渲染不出来（KaTeX parse error: Undefined control sequence: \\textsc" in output
    changed_note(chunk, lambda note: note.replace(r"\textsc", r"\mathrm"))
    assert checked(skill, chunk) == (0, "合格\n")
