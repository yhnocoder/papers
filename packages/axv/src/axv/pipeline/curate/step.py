import shutil
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.catalog.lookup import catalog_papers, catalog_papers_at
from axv.common.errors import AxvError
from axv.pipeline.curate import STAGE
from axv.pipeline.recall import main_text
from axv.pipeline.recall.texts import APPENDIX_FILE, BODY_FILE, LIST, TEXTS, file_lines, kept_texts, text_digests
from axv.pipeline.runtime.agents.chunks import chunk_skills, grouped_by, write_named_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.results import rows_carried
from axv.pipeline.runtime.runs import Run, jsonl_text, read_jsonl, recorded
from axv.pipeline.runtime.status.tables import counts_table, papers_summed_up
from axv.pipeline.runtime.step import Given, Papers, Size, Skill, Step, Taken
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import FEATURED_TIER, INTERESTED, LABELS, TIERS
from axv.pipeline.versions import VERSION, recorded_versions
from axv.skills.checking import PAPERS

NAME = STAGE
REVIEW = "review"
PICK = "pick"
TIERED = "tiers.jsonl"
CARRIED = ("id", "title", VERSION, "tier", main_text.CANDIDATE, "directions", "reason", "summary", "why", "chunk", "from_pdf")
CHUNK_FIELDS = ("id", "title")


class CurateError(AxvError):
    pass


def judged_rows(source: Run) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    reached = {paper["id"]: paper for paper in read_jsonl(source.result / PAPERS)}
    rows = {row["id"]: row for row in read_jsonl(source.result / JUDGMENTS)}
    if any("tier" not in row for row in rows.values()):
        raise CurateError(f"the Main text step of {source.result.parent} judged before it gave tiers; judge the papers again with axv recall")
    recorded_versions(reached.values(), "Main text", source.result.parent, "axv recall --step main-text")
    return reached, rows


def entering(source: Run) -> Papers:
    reached, rows = judged_rows(source)
    return carried(rows.values(), reached)


def as_candidate(paper: Mapping[str, Any]) -> dict[str, Any]:
    return dict.fromkeys(CARRIED) | {
        "id": paper["id"],
        "title": paper["title"],
        VERSION: paper[VERSION],
        "tier": INTERESTED,
        main_text.CANDIDATE: True,
        "directions": [],
    }


def take(given: Given) -> Taken:
    asked = given.asked
    if asked.day is None:
        found = catalog_papers(asked.ids, given.config, given.environment)
        return Taken([as_candidate(found[paper]) for paper in asked.ids])
    origin = given.upstream(main_text.STEP)
    reached, rows = judged_rows(Run.of(origin).part(main_text.NAME))
    taken_from = {main_text.NAME: origin}
    if not asked.ids:
        return Taken(carried(rows.values(), reached), taken_from=taken_from)
    if refused := [paper for paper in asked.ids if paper not in rows or not main_text.enters_curate(rows[paper])]:
        day = asked.day.isoformat()
        why = "; ".join(f"{paper} was not judged by it" if paper not in rows else f"it put {paper} in {LABELS[rows[paper]['tier']]}" for paper in refused)
        raise CurateError(
            f"Curate judges the papers Main text puts in Interested, and Main text of {day} ({Run.of(origin).full_name}) did not for every paper named: {why};"
            f" judge them again first with axv recall {day} {' '.join(refused)}"
        )
    return Taken(carried([rows[paper] for paper in asked.ids], reached), taken_from=taken_from)


def carried(rows: Iterable[dict[str, Any]], reached: Mapping[str, dict[str, Any]]) -> Papers:
    return [{name: (row | reached[row["id"]]).get(name) for name in CARRIED} for row in rows]


def skill_groups(papers: Sequence[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    interested = [paper for paper in papers if main_text.enters_curate(paper)]
    groups = {REVIEW: [paper for paper in interested if main_text.candidate(paper)], PICK: [paper for paper in interested if not main_text.candidate(paper)]}
    return {skill: group for skill, group in groups.items() if group}


def texts_of(part: Run) -> Path:
    return part.work / TEXTS


def read_listing(papers: Sequence[Mapping[str, Any]], folder: Path) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(papers)} 篇，按顺序判断。"]
    for number, paper in enumerate(papers, 1):
        lines += ["", f"## {number}. {paper['id']}", "", paper["title"], "", *own_file_lines(paper, folder)]
    return "\n".join(lines) + "\n"


def pick_listing(papers: Sequence[Mapping[str, Any]], folder: Path) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(papers)} 篇，先只看下面每篇的标题、摘要、总结和理由。"]
    for number, paper in enumerate(papers, 1):
        lines += ["", f"## {number}. {paper['id']}", "", paper["title"], ""]
        lines += [f"- 摘要：{' '.join(paper['abstract'].split())}", f"- 上一步写的总结：{paper['summary']}", f"- 上一步写的理由：{paper['why']}"]
        if paper["reason"]:
            lines.append(f"- 进 Interested 凭的那一条：`{paper['reason']}`")
        lines += own_file_lines(paper, folder)
    return "\n".join(lines) + "\n"


def own_file_lines(paper: Mapping[str, Any], folder: Path) -> list[str]:
    texts = folder / TEXTS / paper["id"]
    appendix = texts / APPENDIX_FILE
    body = len((texts / BODY_FILE).read_text(encoding="utf-8"))
    return file_lines(paper["id"], body, len(appendix.read_text(encoding="utf-8")) if appendix.is_file() else 0, from_pdf=bool(paper["from_pdf"]))


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], given: Given) -> None:
    texts = texts_of(part)
    read = Run.of(given.taken_from[main_text.NAME]).part(main_text.NAME) if main_text.NAME in given.taken_from else None
    obtained = kept_texts(texts, [paper for group in skill_groups(papers).values() for paper in group], given.config, given.environment, read)
    papers = [paper | {"from_pdf": obtained[paper["id"]]} if paper["id"] in obtained else paper for paper in papers]
    groups = skill_groups(papers)
    if PICK in groups:
        found = catalog_papers_at({paper["id"]: paper[VERSION] for paper in groups[PICK]}, given.config, given.environment)
        abstracts = {paper: row["abstract"] for paper, row in found.items()}
        papers = [paper | {"abstract_sha256": sha256(abstracts[paper["id"]].encode()).hexdigest()} if paper["id"] in abstracts else paper for paper in papers]
        groups = skill_groups(papers)
        groups[PICK] = [{**paper, "abstract": abstracts[paper["id"]]} for paper in groups[PICK]]
    listings = {REVIEW: read_listing, PICK: pick_listing}
    chunks = named_chunks(groups, texts, chosen)

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text({name: paper[name] for name in CHUNK_FIELDS} for paper in group), encoding="utf-8")
        for paper in group:
            shutil.copytree(texts / paper["id"], folder / TEXTS / paper["id"])
        (folder / LIST).write_text(listings[chunks[folder.name][0]](group, folder), encoding="utf-8")

    write_named_chunks(part, papers, chunks, write)


def digests(part: Run) -> dict[str, dict[str, str]]:
    found = text_digests(part)
    for row in read_jsonl(part.result / PAPERS):
        if row.get("abstract_sha256"):
            found.setdefault(row["id"], {})["abstract_sha256"] = row["abstract_sha256"]
    return found


def inputs(paper: Mapping[str, Any]) -> dict[str, Any]:
    picked = main_text.enters_curate(paper) and not main_text.candidate(paper)
    return {name: paper.get(name) for name in ("id", VERSION, "tier", main_text.CANDIDATE, *(("summary", "why", "reason") if picked else ()))}


def body_length(texts: Path, paper: Mapping[str, Any]) -> int:
    return len((texts / paper["id"] / BODY_FILE).read_text(encoding="utf-8"))


def named_chunks(
    groups: Mapping[str, Sequence[Mapping[str, Any]]], texts: Path, sizes: Mapping[str, Any]
) -> dict[str, tuple[str, Sequence[Mapping[str, Any]]]]:
    named: dict[str, tuple[str, Sequence[Mapping[str, Any]]]] = {}
    for skill, group in groups.items():
        parts = grouped_by(group, lambda paper: body_length(texts, paper), sizes["chunk_size"], sizes["chunk_chars"]) if skill == REVIEW else [group]
        named |= {skill: (skill, parts[0])} if len(parts) == 1 else {f"{skill}-{number}": (skill, part) for number, part in enumerate(parts, 1)}
    return named


def final_tiers(papers: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]], skills: Mapping[str, str]) -> list[dict[str, Any]]:
    decided = {row["id"]: row for row in judgments}
    tiered: list[dict[str, Any]] = []
    for paper in papers:
        own = {name: paper[name] for name in ("id", "title", "directions", "summary")}
        judged = decided.get(paper["id"])
        if judged is None and main_text.enters_curate(paper):
            continue
        if judged is None:
            tiered.append({**own, "reason": paper["reason"], "tier": paper["tier"], "decided_by": main_text.NAME, "why": paper["why"]})
        else:
            reason = None if judged["tier"] == FEATURED_TIER else paper["reason"]
            tiered.append({**own, "reason": reason, "tier": judged["tier"], "decided_by": skills[judged["chunk"]], "why": judged["why"]})
    return tiered


def statistics(
    tiered: Sequence[Mapping[str, Any]], judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]], skills: Mapping[str, str]
) -> dict[str, Any]:
    tiers = Counter(row["tier"] for row in tiered)
    groups = skill_groups(papers)
    featured_by = Counter(row["decided_by"] for row in tiered if row["tier"] == FEATURED_TIER)
    picking = [row for row in judgments if skills[row["chunk"]] == PICK]
    return {
        "counts": {
            "judged": len(tiered),
            "by_tier": {tier: tiers[tier] for tier in TIERS},
            "candidates": len(groups.get(REVIEW, [])),
            "featured_by_review": featured_by[REVIEW],
            "looked_over": len(groups.get(PICK, [])),
            "read_by_pick": sum(bool(row["read_main_text"]) for row in picking),
            "featured_by_pick": featured_by[PICK],
        },
        "featured_papers": [
            {name: row[name] for name in ("id", "title", "directions", "decided_by", "summary", "why")} for row in tiered if row["tier"] == FEATURED_TIER
        ],
    }


def sum_up(part: Run, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    skills = chunk_skills(part)
    tiered = final_tiers(papers, judgments, skills)
    (part.result / TIERED).write_text(jsonl_text(tiered), encoding="utf-8")
    return {"tiers": recorded(part.result / TIERED, part.folder), "statistics": statistics(tiered, judgments, papers, skills)}


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    marks = [row["tier"], f"by {row['decided_by']}", *filter(None, [row["reason"]]), *row["directions"]]
    return {"judged": " · ".join(marks), "why": row["why"], "note": None}


def outcomes(part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    path = part.result / TIERED
    return {row["id"]: Outcome(NAME, row["tier"], verdict(row)) for row in (read_jsonl(path) if path.is_file() else [])}


def marks(row: Mapping[str, Any]) -> list[str]:
    return [f"by {row['decided_by']}", *row.get("directions", []), *filter(None, [row.get("reason")])]


def shown(statistics: Mapping[str, Any], _folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = [
        counts_table("Final tiers", {LABELS[tier]: counts["by_tier"].get(tier, 0) for tier in TIERS}),
        Text.assemble("Reviewed ", (counted(counts["candidates"], "Featured candidate"), "bold"), f": {counts['featured_by_review']} Featured"),
        Text.assemble(
            "Looked over ",
            (counted(counts["looked_over"], "other Interested paper"), "bold"),
            f": read {counted(counts['read_by_pick'], 'main text')}, {counts['featured_by_pick']} Featured",
        ),
    ]
    if statistics["featured_papers"]:
        parts.append(papers_summed_up("Featured papers", statistics["featured_papers"], marks))
    return parts


def ended(counts: Mapping[str, Any], _papers: int) -> str | None:
    tiers: Mapping[str, int] = counts.get("by_tier") or {}
    return ", ".join(f"{count} {LABELS[tier]}" for tier, count in tiers.items()) if tiers else None


STEP = Step(
    name=NAME,
    title="Curate",
    stage=STAGE,
    skills=(
        Skill(REVIEW, f"{REVIEW}_instructions", "how the agent that reviews the Featured candidates judges"),
        Skill(PICK, f"{PICK}_instructions", "how the agent that looks over the other Interested papers judges"),
    ),
    sizes=(
        Size("chunk_size", 7, "the most Featured candidates one agent reviews"),
        Size("chunk_chars", 420_000, "the most characters of main text one agent that reviews reads, though a longer paper gets a chunk of its own"),
    ),
    timeout=3600,
    model="opus",
    source=main_text.STEP,
    expected=TIERS,
    preparing="Copying the main texts and writing the chunks",
    counts=frozenset(statistics([], [], [], {})["counts"]),
    take=take,
    entering=entering,
    inputs=inputs,
    digests=digests,
    carry=rows_carried(PAPERS, JUDGMENTS, TIERED),
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
    results=(PAPERS, JUDGMENTS, TIERED),
)
