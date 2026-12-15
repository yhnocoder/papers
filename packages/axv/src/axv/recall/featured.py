import shutil
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.main_text import APPENDIX_FILE, BODY_FILE, LIST, TEXTS, candidate, enters_featured, file_lines
from axv.recall.skill import MAIN_TEXT, PICK, REVIEW
from axv.recall.stage import CHUNKS, PAPERS, Run, jsonl_text, read_jsonl, stage_named
from axv.recall.tiers import FEATURED_TIER, TIERS

TIERED = "tiers.jsonl"
CARRIED = ("id", "title", "tier", "featured_candidate", "directions", "reason", "summary", "why", "chunk", "from_pdf")
CHUNK_FIELDS = ("id", "title")


class FeaturedError(AxvError):
    pass


def taken(origin: Path, judgments: str, ids: Sequence[str]) -> list[dict[str, Any]]:
    step = origin / MAIN_TEXT
    staged = {paper["id"]: paper for paper in read_jsonl(step / PAPERS)}
    rows = {row["id"]: row for row in read_jsonl(step / judgments)}
    if any("tier" not in row for row in rows.values()):
        raise FeaturedError(f"the Main text step of {origin} judged before it gave tiers; judge the papers again with axv recall main-text")
    if missing := [paper for paper in ids if paper not in rows]:
        raise FeaturedError(f"the Main text step of {origin} did not judge {', '.join(missing)}")
    chosen = [rows[paper] for paper in ids] if ids else list(rows.values())
    return [{name: (row | staged[row["id"]]).get(name) for name in CARRIED} for row in chosen]


def roles_of(papers: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    groups = {REVIEW: [paper for paper in papers if candidate(paper)], PICK: [paper for paper in papers if enters_featured(paper) and not candidate(paper)]}
    return {role: group for role, group in groups.items() if group}


def text_folder(source: Run, paper: Mapping[str, Any]) -> Path:
    return source.work / CHUNKS / paper["chunk"] / TEXTS / paper["id"]


def read_listing(papers: Sequence[Mapping[str, Any]], folder: Path) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(papers)} 篇，按顺序判断。"]
    for number, paper in enumerate(papers, 1):
        lines += ["", f"## {number}. {paper['id']}", "", paper["title"], "", *own_file_lines(paper, folder)]
    return "\n".join(lines) + "\n"


def pick_listing(papers: Sequence[Mapping[str, Any]], folder: Path) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(papers)} 篇，先只看下面每篇的标题、摘要、总结和理由。"]
    for number, paper in enumerate(papers, 1):
        lines += ["", f"## {number}. {paper['id']}", "", paper["title"], ""]
        lines += [f"- 摘要：{' '.join(paper['abstract'].split())}", f"- 前一步写的总结：{paper['summary']}", f"- 前一步写的理由：{paper['why']}"]
        lines += own_file_lines(paper, folder)
    return "\n".join(lines) + "\n"


def own_file_lines(paper: Mapping[str, Any], folder: Path) -> list[str]:
    texts = folder / TEXTS / paper["id"]
    appendix = texts / APPENDIX_FILE
    body = len((texts / BODY_FILE).read_text(encoding="utf-8"))
    return file_lines(paper["id"], body, len(appendix.read_text(encoding="utf-8")) if appendix.is_file() else 0, from_pdf=bool(paper["from_pdf"]))


def stage_featured(part: Run, papers: Sequence[Mapping[str, Any]], source: Run, abstracts: Mapping[str, str]) -> None:
    groups = roles_of(papers)
    if gone := [paper["id"] for group in groups.values() for paper in group if not text_folder(source, paper).is_dir()]:
        raise FeaturedError(
            f"the main texts that Main text read are gone from {source.work / CHUNKS}: {', '.join(gone)}; judge them again with axv recall main-text"
        )

    if PICK in groups:
        groups[PICK] = [{**paper, "abstract": abstracts[paper["id"]]} for paper in groups[PICK]]
    listings = {REVIEW: read_listing, PICK: pick_listing}

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text({name: paper[name] for name in CHUNK_FIELDS} for paper in group), encoding="utf-8")
        for paper in group:
            shutil.copytree(text_folder(source, paper), folder / TEXTS / paper["id"])
        (folder / LIST).write_text(listings[folder.name](group, folder), encoding="utf-8")

    stage_named(part, papers, groups, write)


def final_tiers(papers: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    decided = {row["id"]: row for row in judgments}
    tiered: list[dict[str, Any]] = []
    for paper in papers:
        own = {name: paper[name] for name in ("id", "title", "directions", "summary", "reason")}
        judged = decided.get(paper["id"])
        if judged is None and enters_featured(paper):
            continue
        if judged is not None and (judged["chunk"] == REVIEW or judged["tier"] == FEATURED_TIER):
            tiered.append({**own, "tier": judged["tier"], "decided_by": judged["chunk"], "why": judged["why"]})
        else:
            tiered.append({**own, "tier": paper["tier"], "decided_by": MAIN_TEXT, "why": paper["why"]})
    return tiered


def statistics(tiered: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    counts = Counter(row["tier"] for row in tiered)
    groups = roles_of(papers)
    reviewed = [row for row in judgments if row["chunk"] == REVIEW]
    picked = [row for row in judgments if row["chunk"] == PICK and row["tier"] == FEATURED_TIER]
    before = {paper["id"]: paper["tier"] for paper in papers}
    return {
        "papers": len(tiered),
        "counts": {tier: counts[tier] for tier in TIERS},
        "candidates": len(groups.get(REVIEW, [])),
        "reviewed": dict(Counter(row["tier"] for row in reviewed)),
        "interested_looked_over": len(groups.get(PICK, [])),
        "picked": len(picked),
        "featured_papers": [
            {name: row[name] for name in ("id", "title", "directions", "decided_by", "summary", "why")} for row in tiered if row["tier"] == FEATURED_TIER
        ],
        "reviewed_papers": [
            {"id": row["id"], "title": row["title"], "main_text": before[row["id"]], "tier": row["tier"], "why": row["why"]}
            for row in tiered
            if row["decided_by"] == REVIEW
        ],
    }


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    marks = [row["tier"], f"by {row['decided_by']}", *filter(None, [row["reason"]]), *row["directions"]]
    return {"judged": " · ".join(marks), "why": row["why"], "note": None}
