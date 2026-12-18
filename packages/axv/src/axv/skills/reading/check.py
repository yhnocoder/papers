import json
import re
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import cast

from checking import Step, field_of, main, problems_against
from katex import failure
from note import NOTE, Image, Note, parsed
from reader import DRAFT, GLOSSARY
from render import seen
from schema import JUDGMENT, REASONS

PROCESS = "process.md"
READER_REPORT = "drafts/reader-report.md"
RENDER = "python3 .skills/reading/render.py"
CHINESE = re.compile(r"[\u3400-\u9fff\u3000-\u303f\uff01-\uff5e]")


@dataclass(frozen=True, slots=True)
class Tier:
    label: str
    least_figures: int
    most_figures: int
    formulas: bool
    drawing: bool


TIERS = {
    "featured": Tier("Featured", 2, 4, formulas=True, drawing=True),
    "interested": Tier("Interested", 0, 1, formulas=False, drawing=False),
}


def glossary_ids(folder: Path) -> set[str]:
    return {term["id"] for term in json.loads((folder / GLOSSARY).read_text(encoding="utf-8"))["terms"]}


def image_problems(folder: Path, image: Image, offered: dict[str, str], tier: Tier) -> list[str]:
    where = f"note.md 第 {image.line} 行的图（{image.src}）"
    problems = [f"{where}没有图注"] if not image.caption else []
    if image.src in offered:
        local = folder / offered[image.src]
        if local.suffix == ".svg" and not seen(local):
            problems.append(f"{where}是 SVG，还没有渲染成 PNG 亲眼看过：运行 {RENDER} {offered[image.src]}，再用 Read 打开 {offered[image.src]}.png")
        return problems
    if not image.drawn:
        return [*problems, f"{where}不是 papers.md 列出的图，引用地址要照抄 papers.md"]
    drawn = folder / image.src
    if not tier.drawing:
        problems.append(f"{where}是自己画的图，{tier.label} 只用论文自己的图")
    elif drawn.suffix != ".svg" or not drawn.is_file():
        problems.append(f"{where}：自己画的图要是 figures/ 下的 SVG 文件，这个文件不存在")
    else:
        if CHINESE.search(drawn.read_text(encoding="utf-8")):
            problems.append(f"{where}的 SVG 里有中文；图里的文字一律用英文，中文说明写在图注里")
        if not seen(drawn):
            problems.append(f"{where}画完或改过之后还没有渲染成 PNG 亲眼看过：运行 {RENDER} {image.src}，再用 Read 打开 {image.src}.png")
    return problems


def count_problems(note: Note, offered: dict[str, str], tier: Tier) -> list[str]:
    count = len(note.images)
    least = min(tier.least_figures, len(offered))
    problems: list[str] = []
    if count > tier.most_figures or count < least:
        span = f"最多 {tier.most_figures} 张" if not least else f"{least} 到 {tier.most_figures} 张"
        problems.append(f"{tier.label} 配图 {span}，note.md 现在有 {count} 张")
    if note.formulas and not tier.formulas:
        problems.append(f"{tier.label} 不用公式，note.md 里有 {len(note.formulas)} 处 $…$")
    return problems


def formula_problems(note: Note) -> list[str]:
    problems: list[str] = []
    for formula in note.formulas:
        if error := failure(formula.tex, display=formula.display):
            fence = "$$" if formula.display else "$"
            problems.append(f"note.md 里的公式 {fence}{formula.tex}{fence} 网页上的 KaTeX 渲染不出来（{error}），改用 KaTeX 支持的写法")
    return problems


def mark_problems(note: Note, glossary: set[str], row: object) -> list[str]:
    terms = field_of(row, "terms")
    new = [str(field_of(term, "id")) for term in cast("list[object]", terms)] if isinstance(terms, list) else []
    problems = [f"[[{mark}]] 既不在术语表里，也不在 judged.jsonl 的 terms 里" for mark in dict.fromkeys(note.marks) if mark not in glossary and mark not in new]
    problems += [f"terms 里的 {term} 术语表已经有了，正文直接用 [[{term}]]，从 terms 里删掉" for term in new if term in glossary]
    problems += [f"terms 里的 {term} 在正文里没有标出，标出它或从 terms 里删掉" for term in new if term not in note.marks]
    return problems


def note_problems(folder: Path, paper: object, row: object) -> list[str]:
    tier = TIERS[str(field_of(paper, "tier"))]
    if not (folder / NOTE).is_file():
        return [f"还没有 {NOTE}"]
    note = parsed((folder / NOTE).read_text(encoding="utf-8"))
    if note.title is None:
        return [f"{NOTE} 的第一行要是「# 标题」"]
    problems = [] if note.body else [f"{NOTE} 标题之后没有正文"]
    figures = field_of(paper, "figures")
    offered = {str(field_of(each, "url")): str(field_of(each, "file")) for each in cast("list[object]", figures)} if isinstance(figures, list) else {}
    for image in note.images:
        problems += image_problems(folder, image, offered, tier)
    problems += count_problems(note, offered, tier)
    problems += formula_problems(note)
    problems += mark_problems(note, glossary_ids(folder), row)
    problems += [f"还没有 {name}" for name in (DRAFT, READER_REPORT, PROCESS) if not (folder / name).is_file()]
    return problems


def folder_problems(folder: Path, papers: list[object], judged: list[object]) -> list[str]:
    rows = {field_of(row, "id"): row for row in judged}
    return [problem for paper in papers for problem in note_problems(folder, paper, rows.get(field_of(paper, "id")))]


if __name__ == "__main__":
    main(Step(partial(problems_against, JUDGMENT, tagged=False), REASONS, own_text="id", papers_sharing_a_text=1, folder_problems=folder_problems))
