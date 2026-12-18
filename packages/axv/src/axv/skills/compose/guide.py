import re
from dataclasses import dataclass
from pathlib import Path

from note import FORMULA, IMAGE, MARK

GUIDES = "guides"
MENTION = re.compile(r"\[\[@(?P<id>[^\]|]*)(?:\|(?P<shown>[^\]]*))?\]\]")
HTML = re.compile(r"<[A-Za-z!/]")
LIST_ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
HEADING = re.compile(r"\s*#")


@dataclass(frozen=True, slots=True)
class Allowed:
    papers: set[str]
    papers_listed: str
    terms: set[str]
    terms_allowed: str


def guide_path(folder: Path, tier: str) -> Path:
    return folder / GUIDES / f"{tier}.md"


def stray_guides(folder: Path, tiers: set[str]) -> list[str]:
    written = sorted(path.name for path in (folder / GUIDES).iterdir()) if (folder / GUIDES).is_dir() else []
    asked = "、".join(f"{GUIDES}/{tier}.md" for tier in sorted(tiers))
    return [f"{GUIDES}/{name} 不是这一次要写的导读；只写 {asked}" for name in written if name not in {f"{tier}.md" for tier in tiers}]


def mentioned(text: str) -> set[str]:
    return {match["id"] for match in MENTION.finditer(text)}


def line_problems(where: str, text: str) -> list[str]:
    problems: list[str] = []
    for number, line in enumerate(text.splitlines(), 1):
        if HEADING.match(line):
            problems.append(f"{where} 第 {number} 行是标题；导读只写段落，不用标题")
        elif LIST_ITEM.match(line):
            problems.append(f"{where} 第 {number} 行是列表；导读只写段落，不用列表")
        if HTML.search(line):
            problems.append(f"{where} 第 {number} 行有 HTML 标签；导读只用 Markdown")
    return problems


def guide_problems(where: str, text: str, allowed: Allowed) -> list[str]:
    if not text.strip():
        return [f"{where} 是空的"]
    problems = line_problems(where, text)
    problems += [f"{where} 里有图（{match['src']}）；导读不放图" for match in IMAGE.finditer(text)]
    problems += [f"{where} 里有公式 {match[0]}；导读不用公式" for match in FORMULA.finditer(text)]
    for match in MENTION.finditer(text):
        if match["id"] not in allowed.papers:
            problems.append(f"{where} 点名的 [[@{match['id']}]] 不是这一版的论文；这一版的论文见 {allowed.papers_listed}")
        if not (match["shown"] or "").strip():
            problems.append(f"{where} 点名的 [[@{match['id']}]] 没有显示文字，要写成 [[@{match['id']}|显示文字]]")
    marks = dict.fromkeys(match["id"].strip() for match in MARK.finditer(text))
    problems += [f"{where} 里的 [[{mark}]] {allowed.terms_allowed}" for mark in marks if mark not in allowed.terms]
    return problems
