import json
from functools import partial
from pathlib import Path
from typing import cast

from checking import Step, field_of, main, problems_against
from guide import GUIDES, Allowed, guide_path, guide_problems, mentioned, stray_guides
from schema import JUDGMENT, REASONS

GLOSSARY = "glossary.json"
FEATURED = "featured"
LABELS = {FEATURED: "Featured", "interested": "Interested"}
TERMS_ALLOWED = "既不在术语表里，也不是今天合并后留下的术语"


def glossary_ids(folder: Path) -> set[str]:
    return {term["id"] for term in json.loads((folder / GLOSSARY).read_text(encoding="utf-8"))["terms"]}


def listed(value: object) -> list[object]:
    return cast("list[object]", value) if isinstance(value, list) else []


def one_group_problems(where: str, group: object, new: set[str], known: set[str]) -> list[str]:
    terms = [str(term) for term in listed(field_of(group, "terms"))]
    keep, better = field_of(group, "keep"), field_of(group, "better")
    problems: list[str] = []
    if unknown := [term for term in terms if term not in new and term not in known]:
        problems.append(f"{where}的 {'、'.join(unknown)} 既不是 terms.md 里今天新起的，也不在术语表里")
    if len(set(terms)) < len(terms):
        problems.append(f"{where}里有重复的 id")
    old = [term for term in terms if term in known]
    if not [term for term in terms if term in new]:
        problems.append(f"{where}里没有今天新起的术语；术语表里已有的词条之间不合并")
    if len(old) > 1:
        problems.append(f"{where}里有 {len(old)} 个术语表已有的 id（{'、'.join(old)}）；术语表里已有的词条之间不合并")
    if keep not in terms:
        problems.append(f"{where}的 keep {keep} 不在这一组的 terms 里")
    elif old and keep != old[0]:
        problems.append(f"{where}里有术语表已有的 {old[0]}，keep 要写它")
    if better is not None and (not old or better not in terms or better not in new):
        problems.append(f"{where}的 better 只能是这一组里今天新起的术语，并且只在 keep 是术语表已有的 id 时才写")
    return problems


def group_problems(groups: list[object], new: set[str], known: set[str]) -> list[str]:
    problems: list[str] = []
    seen: dict[str, int] = {}
    for number, group in enumerate(groups, 1):
        problems += one_group_problems(f"same 第 {number} 组", group, new, known)
        for term in (str(term) for term in listed(field_of(group, "terms"))):
            if term in seen:
                problems.append(f"{term} 同时出现在第 {seen[term]} 组和第 {number} 组")
            seen.setdefault(term, number)
    return problems


def kept_ids(groups: list[object], new: set[str], known: set[str]) -> set[str]:
    gone = {str(term) for group in groups for term in listed(field_of(group, "terms")) if term != field_of(group, "keep")}
    return (known | new) - gone


def featured_problems(text: str, papers: list[str]) -> list[str]:
    if missing := [paper for paper in papers if paper not in mentioned(text)]:
        return [f"{GUIDES}/featured.md 没有写到 {'、'.join(missing)}；Featured 每篇都要写一段，并用 [[@id|显示文字]] 点名"]
    return []


def folder_problems(folder: Path, papers: list[object], judged: list[object]) -> list[str]:
    asked, row = papers[0], judged[0] if judged else None
    new = {str(field_of(term, "id")) for term in listed(field_of(asked, "terms"))}
    known = glossary_ids(folder)
    groups = listed(field_of(row, "same"))
    problems = group_problems(groups, new, known)
    terms = kept_ids(groups, new, known)
    guides = cast("dict[str, list[object]]", field_of(asked, "guides") or {})
    problems += stray_guides(folder, set(guides))
    for tier, listed_papers in guides.items():
        path = guide_path(folder, tier)
        if not path.is_file():
            problems.append(f"还没有 {GUIDES}/{tier}.md")
            continue
        text = path.read_text(encoding="utf-8")
        ids = [str(field_of(paper, "id")) for paper in listed_papers]
        allowed = Allowed(set(ids), f"papers.md 的 {LABELS[tier]} 一节", terms, TERMS_ALLOWED)
        problems += guide_problems(f"{GUIDES}/{tier}.md", text, allowed)
        if tier == FEATURED:
            problems += featured_problems(text, ids)
    return problems


if __name__ == "__main__":
    main(Step(partial(problems_against, JUDGMENT, tagged=False), REASONS, own_text="id", papers_sharing_a_text=1, folder_problems=folder_problems))
