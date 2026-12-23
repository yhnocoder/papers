from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.catalog.lookup import catalog_papers
from axv.common.buckets import Remote
from axv.common.errors import AxvError
from axv.common.progress import status_line
from axv.common.uploads import Context, Uploads
from axv.papers.main_texts import MainText, main_texts
from axv.papers.shelf import Shelf
from axv.papers.target import Versioned
from axv.pipeline.recall import STAGE, abstract
from axv.pipeline.recall.texts import BODY_FILE, LIST, TEXTS, file_lines, text_digests, write_text
from axv.pipeline.runtime.agents.chunks import grouped_by, write_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.results import rows_carried
from axv.pipeline.runtime.runs import Run, jsonl_text, read_jsonl
from axv.pipeline.runtime.status.tables import counts_table, papers_summed_up, papers_table
from axv.pipeline.runtime.step import Given, Papers, Size, Skill, Step, Taken, fields
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import INTERESTED, LABELS, MAIN_TEXT_TIERS, OUT, RELATED, SKIM
from axv.pipeline.versions import VERSION, recorded_versions
from axv.skills.checking import PAPERS

NAME = "main-text"
CANDIDATE = "featured_candidate"
CHUNK_FIELDS = ("id", "title", "question")


class MainTextError(AxvError):
    pass


def judged_by_abstract(folder: Path, kept: Callable[[Mapping[str, Any]], bool]) -> Papers:
    papers = read_jsonl(folder / PAPERS)
    versions = recorded_versions(papers, "Abstract", folder.parent, "axv recall")
    titles = {paper["id"]: paper["title"] for paper in papers}
    rows = read_jsonl(folder / JUDGMENTS)
    return [{"id": row["id"], "title": titles[row["id"]], VERSION: versions[row["id"]], "question": row.get("question")} for row in rows if kept(row)]


def entering(source: Run) -> Papers:
    return judged_by_abstract(source.result, abstract.enters_main_text)


def take(given: Given) -> Taken:
    asked = given.asked
    if asked.day is None:
        found = catalog_papers(asked.ids, given.config, given.environment)
        return Taken([{"id": paper, "title": found[paper]["title"], VERSION: found[paper][VERSION], "question": None} for paper in asked.ids])
    screened = given.upstream(abstract.STEP)
    part = Run.of(screened).part(abstract.NAME)
    if not asked.ids:
        return Taken(entering(part), taken_from={abstract.NAME: screened})
    judged = {row["id"]: row for row in read_jsonl(part.result / JUDGMENTS)}
    letting_in = {paper["id"]: paper for paper in entering(part)}
    if refused := [paper for paper in asked.ids if paper not in letting_in]:
        why = "; ".join(f"{paper} was not judged by it" if paper not in judged else f"it judged {paper} {judged[paper]['interest']}" for paper in refused)
        day = asked.day.isoformat()
        raise MainTextError(
            f"Main text reads the papers Abstract lets in, and Abstract of {day} ({Run.of(screened).full_name}) does not let in every paper named: {why};"
            f" judge them again from their abstracts with axv recall {day} {' '.join(refused)}"
        )
    return Taken([letting_in[paper] for paper in asked.ids], taken_from={abstract.NAME: screened})


def listing(folder: Path, papers: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(papers)} 篇，按顺序判断。"]
    for number, paper in enumerate(papers, 1):
        body = (folder / TEXTS / paper["id"] / BODY_FILE).read_text(encoding="utf-8").splitlines()
        headings = [f"{n} {line[:100]}" for n, line in enumerate(body, 1) if line.startswith(("# ", "## ", "### "))]
        chars = paper["chars"]
        files = file_lines(paper["id"], chars["body"], chars["appendix"], from_pdf=paper["from_pdf"], reading="选读")
        question = f"- 摘要筛选留下的问题：{paper['question']}" if paper["question"] else "- 摘要筛选留下的问题：没有"
        lines += ["", f"## {number}. {paper['id']}", "", f"正文共 {len(body)} 行。章节起始行如下。", *headings, "", paper["title"], "", *files, question]
    return "\n".join(lines) + "\n"


def write_chunk(folder: Path, papers: Sequence[Mapping[str, Any]], texts: Mapping[str, MainText]) -> None:
    (folder / PAPERS).write_text(jsonl_text({name: paper[name] for name in CHUNK_FIELDS} for paper in papers), encoding="utf-8")
    for paper in papers:
        write_text(folder / TEXTS / paper["id"], texts[paper["id"]])
    (folder / LIST).write_text(listing(folder, papers), encoding="utf-8")


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], given: Given) -> None:
    stderr = given.environment.stderr
    with status_line(stderr, f"Obtaining the main text of {counted(len(papers), 'paper')}") as say:
        texts, missing = main_texts([Versioned(paper["id"], paper[VERSION]) for paper in papers], given.config, given.environment, say)
    if missing:
        stderr.write(f"No main text, so not judged: {', '.join(missing)}\n")
    rows: Papers = [
        {
            **{name: paper[name] for name in CHUNK_FIELDS},
            VERSION: texts[paper["id"]].version if paper["id"] in texts else None,
            "chars": {"body": len(texts[paper["id"]].body), "appendix": len(texts[paper["id"]].appendix)} if paper["id"] in texts else None,
            "from_pdf": texts[paper["id"]].from_pdf if paper["id"] in texts else None,
            "missing": missing.get(paper["id"]),
        }
        for paper in papers
    ]
    obtained = [paper for paper in rows if paper["id"] in texts]
    groups = grouped_by(obtained, lambda paper: paper["chars"]["body"], chosen["chunk_size"], chosen["chunk_chars"])
    write_chunks(part, NAME, rows, groups, lambda folder, group: write_chunk(folder, group, texts))


def digests(part: Run) -> dict[str, dict[str, str]]:
    return text_digests(part)


def originals(result: Path, remote: Remote, context: Context) -> Uploads:
    rows = read_jsonl(result / NAME / PAPERS)
    read = [Versioned(row["id"], row[VERSION]) for row in rows if row.get(VERSION) and not row.get("missing")]
    return Uploads(before=Shelf(remote.pool).uploads(context.papers, read, context.stderr))


def candidate(row: Mapping[str, Any]) -> bool:
    return bool(row.get(CANDIDATE))


def enters_curate(row: Mapping[str, Any]) -> bool:
    return row["tier"] == INTERESTED


def cannot_judge(row: Mapping[str, Any]) -> bool:
    return row["tier"] == RELATED and row["reason"] is not None


def listed(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str], fields: Sequence[str]) -> list[dict[str, Any]]:
    return [{"id": row["id"], "title": titles.get(row["id"], ""), **{name: row[name] for name in fields}} for row in judgments]


def statistics(judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    titles = {paper["id"]: paper["title"] for paper in papers}
    tiers = Counter(row["tier"] for row in judgments)
    in_scope = [row for row in judgments if row["tier"] in (INTERESTED, SKIM, RELATED)]

    def by_reason(tier: str) -> dict[str, int]:
        return dict(Counter(row["reason"] for row in judgments if row["tier"] == tier and row["reason"]).most_common())

    return {
        "counts": {
            "judged": len(judgments),
            "by_tier": {tier: tiers[tier] for tier in MAIN_TEXT_TIERS},
            "in_scope_by_direction": dict(Counter(direction for row in in_scope for direction in row["directions"]).most_common()),
            "interested_by_reason": by_reason(INTERESTED),
            "out_by_reason": by_reason(OUT),
        },
        "interested_papers": listed([row for row in judgments if row["tier"] == INTERESTED], titles, ("directions", "reason", "summary", "why")),
        "cannot_judge": listed([row for row in judgments if cannot_judge(row)], titles, ("reason", "why", "summary")),
        "without_text": [{"id": paper["id"], "title": paper["title"], "missing": paper["missing"]} for paper in papers if paper["missing"]],
    }


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    marks = [row["tier"], *(["featured candidate"] if candidate(row) else []), *filter(None, [row["reason"]]), *row["directions"]]
    return {"judged": " · ".join(marks), "why": row["why"], "note": row["answer"]}


def sum_up(_part: Run, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    return {"statistics": statistics(judgments, papers)}


def outcomes(part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    path = part.result / JUDGMENTS
    return {row["id"]: Outcome(NAME, row["tier"], verdict(row)) for row in (read_jsonl(path) if path.is_file() else [])}


def marks(row: Mapping[str, Any]) -> list[str]:
    return [*(["featured candidate"] if row.get(CANDIDATE) else []), *row.get("directions", []), *filter(None, [row.get("reason")])]


def shown(statistics: Mapping[str, Any], _folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = []
    if counts["judged"]:
        parts.append(counts_table("Tiers", {LABELS[tier]: counts["by_tier"].get(tier, 0) for tier in MAIN_TEXT_TIERS}))
        interested = counted(counts["by_tier"][INTERESTED], "Interested paper")
        parts.append(Text.assemble("Enters Curate: ", (interested, "bold")))
        parts += [
            counts_table(title, counts[key])
            for title, key in (
                ("In scope, by direction", "in_scope_by_direction"),
                ("Interested, technical reports", "interested_by_reason"),
                ("Out, by reason", "out_by_reason"),
            )
            if counts[key]
        ]
        parts += [
            papers_summed_up(title, statistics[key], marks)
            for title, key in (("Interested papers", "interested_papers"), ("Cannot judge, so they are Related", "cannot_judge"))
            if statistics[key]
        ]
    if statistics["without_text"]:
        parts.append(papers_table("No main text, so not judged", statistics["without_text"], "missing", style="yellow"))
    return parts


def ended(counts: Mapping[str, Any], papers: int) -> str | None:
    tiers: Mapping[str, int] = counts.get("by_tier") or {}
    return f"{tiers[INTERESTED]} of {papers} are Interested and enter Curate" if INTERESTED in tiers else None


STEP = Step(
    name=NAME,
    title="Main text",
    stage=STAGE,
    skills=(Skill(NAME, "instructions", "how the Main text step judges"),),
    sizes=(
        Size("chunk_size", 14, "the most papers one agent judges"),
        Size("chunk_chars", None, "the most characters of main text in a chunk, though a longer paper gets a chunk of its own"),
    ),
    timeout=1800,
    model="sonnet",
    source=abstract.STEP,
    expected=MAIN_TEXT_TIERS,
    preparing="Obtaining the main texts and writing the chunks",
    counts=frozenset(statistics([], [])["counts"]),
    carry=rows_carried(PAPERS, JUDGMENTS),
    take=take,
    entering=entering,
    inputs=fields("id", VERSION, "question"),
    digests=digests,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
    uploads=originals,
)
