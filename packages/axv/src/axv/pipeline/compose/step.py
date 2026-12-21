import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.common.errors import AxvError, UsageError
from axv.pipeline.compose import STAGE
from axv.pipeline.compose.day import DayRuns, day_of
from axv.pipeline.compose.plan import ABSTRACTS, ABSTRACTS_FILE, EDITING, GUIDED, GUIDES_FILE, PLAN_FILE, TERMS_FILE, WRITTEN_BY, Plan
from axv.pipeline.compose.published import sources_before_runs_named_them, uploads
from axv.pipeline.compose.terms import grown, merged
from axv.pipeline.curate import step as curate
from axv.pipeline.reading import step as reading
from axv.pipeline.reading.step import GLOSSARY, GLOSSARY_FILE, GLOSSARY_INDEX, glossary_index
from axv.pipeline.recall import abstract, main_text
from axv.pipeline.runtime.agents.chunks import CHUNKS, write_named_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.runs import Run, json_text, jsonl_text, located, read_json
from axv.pipeline.runtime.step import DataFile, Given, Papers, Size, Skill, Step, Taken
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import LABELS, RELATED
from axv.pipeline.translate import step as translate
from axv.skills.checking import PAPERS

NAME = STAGE
FEEDBACK = "feedback"
CHUNK_SIZE = "chunk_size"
GUIDES = "guides"
NOTES = "notes"
TERMS_LIST = "terms.md"
LIST = "papers.md"


class ComposeError(AxvError):
    pass


def day_runs(given: Given) -> DayRuns:
    if given.asked.day is None or given.asked.ids:
        raise UsageError("Compose puts a whole day together: name DATE alone")
    return DayRuns(
        abstract=given.upstream(abstract.STEP),
        main_text=given.upstream(main_text.STEP),
        curate=given.upstream(curate.STEP),
        reading=given.current(reading.STEP),
        translate=given.current(translate.STEP),
    )


def take(given: Given) -> Taken:
    runs = day_runs(given)
    day = day_of(str(given.asked.day), runs)
    taken_from = {name: run for name, run in runs.named().items() if run is not None}
    return Taken(
        [{"id": paper["id"], "version": day.versions[paper["id"]], "tier": day.pipeline_tier(paper["id"])} for paper in day.papers], taken_from=taken_from
    )


def editing_listing(item: Mapping[str, Any]) -> str:
    lines = ["# 这一次要写的导读", "", f"共 {len(item['guides'])} 版：{'、'.join(LABELS[tier] for tier in item['guides'])}。"]
    if not item["guides"]:
        lines[-1] = "这一次不写导读，只合并术语。"
    for tier, papers in item["guides"].items():
        lines += ["", f"## {LABELS[tier]}（{len(papers)} 篇），写到 `{GUIDES}/{tier}.md`"]
        for paper in papers:
            lines += ["", f"### {paper['id']}", "", paper["title"], "", f"笔记：`{NOTES}/{paper['id']}.md`"]
    return "\n".join(lines) + "\n"


def related_listing(item: Mapping[str, Any]) -> str:
    lines = [f"# Related 的论文（{len(item['papers'])} 篇）", "", f"导读写到 `{GUIDES}/{RELATED}.md`。"]
    for paper in item["papers"]:
        lines += ["", f"## {paper['id']}", "", paper["title"]]
        if paper["summary"]:
            lines += ["", f"总结：{paper['summary']}"]
        lines += ["", f"摘要：{paper['abstract']}"]
    return "\n".join(lines) + "\n"


def terms_listing(terms: Sequence[Mapping[str, str]]) -> str:
    lines = ["# 今天新起的术语", "", "每行依次是 id、中文名、英文名、解释，以及出自哪篇论文。", ""]
    lines += [f"- `{term['id']}`：{term['term']}（{term['en']}）。{term['def']}（{term['paper']}）" for term in terms]
    return "\n".join(lines) + "\n"


def write_glossary(folder: Path, glossary: Path) -> None:
    shutil.copyfile(glossary, folder / GLOSSARY_FILE)
    (folder / GLOSSARY_INDEX).write_text(glossary_index(glossary), encoding="utf-8")


def write_editing(folder: Path, item: Mapping[str, Any], glossary: Path) -> None:
    guides = {tier: [{**paper, "note": f"{NOTES}/{paper['id']}.md"} for paper in papers] for tier, papers in item["guides"].items()}
    (folder / PAPERS).write_text(jsonl_text([{"id": EDITING, "guides": guides, "terms": item["terms"]}]), encoding="utf-8")
    (folder / LIST).write_text(editing_listing(item), encoding="utf-8")
    (folder / NOTES).mkdir()
    for paper in (paper for papers in item["guides"].values() for paper in papers):
        shutil.copyfile(paper["note"], folder / NOTES / f"{paper['id']}.md")
    if item["terms"]:
        (folder / TERMS_LIST).write_text(terms_listing(item["terms"]), encoding="utf-8")
    write_glossary(folder, glossary)


def write_related(folder: Path, item: Mapping[str, Any], glossary: Path) -> None:
    (folder / PAPERS).write_text(jsonl_text([item]), encoding="utf-8")
    (folder / LIST).write_text(related_listing(item), encoding="utf-8")
    write_glossary(folder, glossary)


GUIDE_WRITERS = {EDITING: write_editing, RELATED: write_related}


def skill_of(item: Mapping[str, Any]) -> str:
    return item["id"] if item["id"] in GUIDE_WRITERS else ABSTRACTS


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], _given: Given) -> None:
    guiding = [item for item in papers if item["id"] in GUIDE_WRITERS]
    abstracts = [item for item in papers if item["id"] not in GUIDE_WRITERS]
    size = chosen[CHUNK_SIZE]
    groups = [abstracts[start : start + size] for start in range(0, len(abstracts), size)]
    width = max(2, len(str(len(groups))))
    chunks: dict[str, tuple[str, Sequence[Mapping[str, Any]]]] = {item["id"]: (item["id"], [item]) for item in guiding}
    chunks |= {f"{ABSTRACTS}-{number:0{width}d}": (ABSTRACTS, group) for number, group in enumerate(groups, 1)}

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        if (skill := skill_of(group[0])) in GUIDE_WRITERS:
            GUIDE_WRITERS[skill](folder, group[0], Path(chosen[GLOSSARY]))
        else:
            (folder / PAPERS).write_text(jsonl_text(group), encoding="utf-8")

    write_named_chunks(part, [{"id": item["id"], "skill": skill_of(item)} for item in papers], chunks, write)


def written_guides(part: Run, plan: Plan) -> dict[str, Any]:
    def written(tier: str) -> dict[str, Any]:
        text = (part.work / CHUNKS / WRITTEN_BY[tier] / GUIDES / f"{tier}.md").read_text(encoding="utf-8")
        return {"papers": plan.rosters[tier], "text": text.strip() + "\n", "run": part.name}

    return {tier: written(tier) if tier in plan.writing else plan.kept.get(tier) for tier in GUIDED}


def sum_up(part: Run, judgments: Sequence[Mapping[str, Any]], _papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    held = read_json(part.result / PLAN_FILE)
    plan = Plan.from_json(held)
    translated = [{"id": row["id"], "abstract_zh": row["abstract_zh"], "run": part.name} for row in judgments if row["chunk"] not in GUIDE_WRITERS]
    abstracts = {**plan.abstracts, **{row["id"]: row for row in translated}}
    (part.result / ABSTRACTS_FILE).write_text(jsonl_text(abstracts[paper] for paper in sorted(abstracts)), encoding="utf-8")
    edited = [row for row in judgments if row["chunk"] == EDITING]
    statistics: dict[str, Any] = {
        "counts": {"judged": len(judgments), "guides_written": 0, "abstracts_translated": len(translated), "terms_added": 0, "terms_merged": 0},
        "guides": {},
        "better": [],
    }
    if not plan.guide_chunks <= {row["chunk"] for row in judgments}:
        return {"statistics": statistics}
    guides = written_guides(part, plan)
    (part.result / GUIDES_FILE).write_text(json_text(guides), encoding="utf-8")
    glossary = {term["id"]: term for term in held["glossary"]}
    result = merged(plan.terms, edited[0]["same"] if edited else [], glossary)
    (part.result / TERMS_FILE).write_text(
        json_text({"ids": result.ids, "added": result.added, "merged": result.merged, "better": result.better}), encoding="utf-8"
    )
    (part.result / GLOSSARY_FILE).write_text(json_text({"terms": grown(held["glossary"], result.added)}), encoding="utf-8")
    statistics["counts"] |= {
        "guides_written": len(plan.writing),
        "terms_added": len(result.added),
        "terms_merged": sum(len(each["from"]) for each in result.merged),
    }
    statistics["guides"] = {tier: None if guide is None else guide["run"] for tier, guide in guides.items()}
    statistics["better"] = result.better
    return {"statistics": statistics}


def outcomes(_part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    return {}


def shown(statistics: Mapping[str, Any], folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = []
    if statistics["guides"]:
        guides = [f"{LABELS[tier]} {'none' if run is None else f'from {run}'}" for tier, run in statistics["guides"].items()]
        parts.append(Text(f"Guides: {', '.join(guides)}"))
    parts.append(
        Text(
            f"{counted(counts['abstracts_translated'], 'abstract')} translated; {counted(counts['terms_added'], 'term')} added to the glossary,"
            f" {counts['terms_merged']} merged into others"
        )
    )
    parts += [Text(f"Better definition of {each['id']} from {each['from']}: {each['new']}", style="yellow") for each in statistics["better"]]
    if edition := statistics.get("edition"):
        tiers = ", ".join(f"{count} {LABELS[tier]}" for tier, count in edition["by_tier"].items())
        parts.append(Text.assemble("Edition: ", (str(located(edition["path"], folder)), "cyan"), f", {tiers}; feedback up to {edition['feedback_seq']}"))
    return parts


def ended(counts: Mapping[str, Any], _papers: int) -> str | None:
    if "guides_written" not in counts:
        return None
    return f"{counted(counts['guides_written'], 'guide')} written, {counted(counts['abstracts_translated'], 'abstract')} translated"


STEP = Step(
    name=NAME,
    title="Compose",
    stage=STAGE,
    skills=(
        Skill(EDITING, f"{EDITING}_instructions", "how the guides of Featured and Interested are written", model="opus"),
        Skill(RELATED, f"{RELATED}_instructions", "how the guide of Related is written", model="sonnet"),
        Skill(ABSTRACTS, f"{ABSTRACTS}_instructions", "how the abstracts of Related papers are translated", model="haiku"),
    ),
    sizes=(Size(CHUNK_SIZE, 20, "the most abstracts one agent translates"),),
    timeout=3600,
    model=None,
    source=curate.STEP,
    expected=(),
    preparing="Reading the runs of the day and writing the chunks",
    counts=frozenset(("judged", "guides_written", "abstracts_translated", "terms_added", "terms_merged")),
    take=take,
    entering=None,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
    files=(
        DataFile(GLOSSARY, "the glossary, a JSON file that the new terms of the notes are merged into", cached=GLOSSARY_FILE),
        DataFile(FEEDBACK, "the feedback of the reader, a JSONL file whose last tier for a paper wins over the tier the pipeline gave it"),
    ),
    has_taste=False,
    results=(PAPERS, JUDGMENTS, GUIDES_FILE, TERMS_FILE, ABSTRACTS_FILE),
    uploads=uploads,
    sources=sources_before_runs_named_them,
)
