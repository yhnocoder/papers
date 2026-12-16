import shutil
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.abstract import enters_main_text
from axv.recall.config import SIZES
from axv.recall.main_text import APPENDIX_FILE, BODY_FILE, LIST, TEXTS, candidate, enters_curate, file_lines, grouped_by
from axv.recall.skill import ABSTRACT, MAIN_TEXT, PICK, REVIEW, role_of
from axv.recall.stage import CHUNKS, PAPERS, RUN, Run, jsonl_text, read_json, read_jsonl, stage_named
from axv.recall.tiers import FEATURED_TIER, INTERESTED, RELATED, TIERS

TIERED = "tiers.jsonl"
CARRIED = ("id", "title", "tier", "featured_candidate", "directions", "reason", "summary", "why", "chunk", "from_pdf")
CHUNK_FIELDS = ("id", "title")


class CurateError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Chosen:
    papers: list[dict[str, Any]]
    filtered_by_abstract: dict[str, str]


def taken(origin: Path, judgments: str, ids: Sequence[str]) -> Chosen:
    step = origin / MAIN_TEXT
    staged = {paper["id"]: paper for paper in read_jsonl(step / PAPERS)}
    rows = {row["id"]: row for row in read_jsonl(step / judgments)}
    if any("tier" not in row for row in rows.values()):
        raise CurateError(f"the Main text step of {origin} judged before it gave tiers; judge the papers again with axv recall main-text")
    if not ids:
        return Chosen(carried(list(rows.values()), staged), {})
    unjudged = [paper for paper in ids if paper not in rows]
    abstract = abstract_rows(origin, judgments)
    filtered = {paper: abstract[paper]["reason"] for paper in unjudged if paper not in staged and paper in abstract and not enters_main_text(abstract[paper])}
    if missing := [paper for paper in unjudged if paper not in filtered]:
        reasons = "; ".join(unjudged_because(paper, staged, abstract) for paper in missing)
        raise CurateError(f"the Main text step of {origin} did not judge {len(missing)} of the papers asked: {reasons}")
    if not (left := [paper for paper in ids if paper in rows]):
        raise CurateError(f"Abstract filtered out every paper asked ({', '.join(filtered)}), so nothing is left to curate")
    return Chosen(carried([rows[paper] for paper in left], staged), filtered)


def carried(rows: Iterable[dict[str, Any]], staged: Mapping[str, dict[str, Any]]) -> list[dict[str, Any]]:
    return [{name: (row | staged[row["id"]]).get(name) for name in CARRIED} for row in rows]


def abstract_rows(origin: Path, judgments: str) -> dict[str, Mapping[str, Any]]:
    went_on_from = read_json(origin / RUN).get("from")
    for run in (origin, *([Path(went_on_from)] if went_on_from else [])):
        if (path := run / ABSTRACT / judgments).is_file():
            return {row["id"]: row for row in read_jsonl(path)}
    return {}


def unjudged_because(paper: str, staged: Mapping[str, Mapping[str, Any]], abstract: Mapping[str, Mapping[str, Any]]) -> str:
    if paper in staged and staged[paper]["missing"]:
        return f"{paper} had no main text ({staged[paper]['missing']})"
    if paper in staged:
        return f"{paper} reached Main text but has no judgment"
    if paper in abstract:
        return f"{paper} was let through by Abstract but never reached Main text"
    return f"{paper} is not among the papers of this run"


def roles_of(papers: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    entering = [paper for paper in papers if enters_curate(paper)]
    groups = {REVIEW: [paper for paper in entering if candidate(paper)], PICK: [paper for paper in entering if not candidate(paper)]}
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


def stage_curate(part: Run, papers: Sequence[Mapping[str, Any]], source: Run, abstracts: Mapping[str, str]) -> None:
    groups = roles_of(papers)
    if gone := [paper["id"] for group in groups.values() for paper in group if not text_folder(source, paper).is_dir()]:
        raise CurateError(
            f"the main texts that Main text read are gone from {source.work / CHUNKS}: {', '.join(gone)}; judge them again with axv recall main-text"
        )

    if PICK in groups:
        groups[PICK] = [{**paper, "abstract": abstracts[paper["id"]]} for paper in groups[PICK]]
    listings = {REVIEW: read_listing, PICK: pick_listing}

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text({name: paper[name] for name in CHUNK_FIELDS} for paper in group), encoding="utf-8")
        for paper in group:
            shutil.copytree(text_folder(source, paper), folder / TEXTS / paper["id"])
        (folder / LIST).write_text(listings[role_of(folder.name)](group, folder), encoding="utf-8")

    stage_named(part, papers, named_chunks(groups, source), write)


def body_length(source: Run, paper: Mapping[str, Any]) -> int:
    return len((text_folder(source, paper) / BODY_FILE).read_text(encoding="utf-8"))


def named_chunks(groups: Mapping[str, Sequence[Mapping[str, Any]]], source: Run) -> dict[str, Sequence[Mapping[str, Any]]]:
    named: dict[str, Sequence[Mapping[str, Any]]] = {}
    sizes = SIZES[MAIN_TEXT]
    for role, group in groups.items():
        parts = grouped_by(group, lambda paper: body_length(source, paper), sizes["chunk_size"], sizes["chunk_chars"]) if role == REVIEW else [group]
        named |= {role: parts[0]} if len(parts) == 1 else {f"{role}-{number}": part for number, part in enumerate(parts, 1)}
    return named


def final_tiers(papers: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    decided = {row["id"]: row for row in judgments}
    tiered: list[dict[str, Any]] = []
    for paper in papers:
        own = {name: paper[name] for name in ("id", "title", "directions", "summary")}
        judged = decided.get(paper["id"])
        if judged is None and enters_curate(paper):
            continue
        if judged is not None and (role_of(judged["chunk"]) == REVIEW or judged["tier"] == FEATURED_TIER):
            tiered.append({**own, "reason": None, "tier": judged["tier"], "decided_by": role_of(judged["chunk"]), "why": judged["why"]})
        else:
            tiered.append({**own, "reason": paper["reason"], "tier": paper["tier"], "decided_by": MAIN_TEXT, "why": paper["why"]})
    return tiered


def statistics(tiered: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    tiers = Counter(row["tier"] for row in tiered)
    groups = roles_of(papers)
    reviewed = [row for row in tiered if row["decided_by"] == REVIEW]
    reviewed_tiers = Counter(row["tier"] for row in reviewed)
    picked = [row for row in judgments if role_of(row["chunk"]) == PICK and row["tier"] == FEATURED_TIER]
    return {
        "counts": {
            "judged": len(tiered),
            "by_tier": {tier: tiers[tier] for tier in TIERS},
            "review": {"candidates": len(groups.get(REVIEW, [])), "by_tier": {tier: reviewed_tiers[tier] for tier in (FEATURED_TIER, INTERESTED, RELATED)}},
            "pick": {"looked_over": len(groups.get(PICK, [])), "picked": len(picked)},
        },
        "featured_papers": [
            {name: row[name] for name in ("id", "title", "directions", "decided_by", "summary", "why")} for row in tiered if row["tier"] == FEATURED_TIER
        ],
        "demoted_candidates": [{name: row[name] for name in ("id", "title", "summary", "why")} for row in reviewed if row["tier"] == RELATED],
    }


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    marks = [row["tier"], f"by {row['decided_by']}", *filter(None, [row["reason"]]), *row["directions"]]
    return {"judged": " · ".join(marks), "why": row["why"], "note": None}
