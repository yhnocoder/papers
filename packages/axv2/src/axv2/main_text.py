from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from time import monotonic
from uuid import UUID

from prefect import flow, get_run_logger, task
from prefect.cache_policies import INPUTS, RUN_ID
from prefect.runtime import flow_run
from pydantic import BaseModel, PositiveInt
from typing_extensions import TypeIs

from .abstract import AbstractRun
from .agent import FALLBACKS, Model, Skill, agent_sessions, batch_task, run_with_fallback
from .catalog import lookup
from .full_text import FullTextPaper, prepare_paper
from .grouping import Grouping, group
from .judgments import JUDGMENT_CACHE, check_input_format, collect, freeze, judge
from .papers import ConversionError, Paper, PaperUnavailable, paper_names
from .papers.fetch import fetch
from .skills.main_text.schema import JUDGMENT
from .skills.main_text.schema import AnyJudgment as MainTextJudgment
from .usage import measured

DEFAULT_GROUPING = Grouping(max_papers=14)
INPUT_FORMAT_VERSION = "main-text-v1"


class MainTextPaper(FullTextPaper):
    question: str | None = None


class MainTextResult(BaseModel):
    paper: MainTextPaper
    judgment: MainTextJudgment


@dataclass(frozen=True)
class MainTextRun:
    id: UUID
    papers: list[MainTextPaper]
    results: list[MainTextResult]
    grouping: Grouping
    model: str | Model
    missing: dict[str, str]

    def __iter__(self):
        return iter(self.results)

    def __len__(self):
        return len(self.results)

    def __getitem__(self, index):
        return self.results[index]


@task(persist_result=True, cache_policy=RUN_ID + INPUTS, retries=0)
def prepare_main_text(
    papers: list[str] | list[Paper] | list[MainTextPaper],
) -> tuple[list[MainTextPaper], dict[str, str]]:
    logger = get_run_logger()
    started = monotonic()
    total = len(papers)
    logger.info("Preparing main text for %d papers", total)
    if fixed_inputs(papers):
        paper_names([p.paper.name for p in papers])
        records = papers
    else:
        records = lookup(paper_names(papers))

    inputs = []
    missing = {}
    origins = Counter()
    for i, record in enumerate(records, 1):
        paper = record.paper
        start = monotonic()
        try:
            if isinstance(record, MainTextPaper):
                record.check_converter()
                origin = fetch(paper, record.source, refresh=False).origin
                item = record
            else:
                full, origin = prepare_paper(paper, record.title)
                item = MainTextPaper(**full.model_dump())
        except (PaperUnavailable, ConversionError) as error:
            logger.warning("[%d/%d] %s failed in %.1fs: %s", i, total, paper.name, monotonic() - start, error)
            if isinstance(record, MainTextPaper):
                raise
            missing[paper.id] = str(error)
            continue
        except Exception:
            logger.exception("[%d/%d] %s failed in %.1fs", i, total, paper.name, monotonic() - start)
            raise
        inputs.append(item)
        origins[origin] += 1
        logger.info("[%d/%d] %s %s %s %.1fs", i, total, paper.name, item.source.upper(), origin, monotonic() - start)

    logger.info(
        "Prepared %d/%d papers in %.1fs (local %d, R2 %d, arXiv %d, missing %d)",
        len(inputs),
        total,
        monotonic() - started,
        origins["local"],
        origins["R2"],
        origins["arXiv"],
        len(missing),
    )
    return inputs, missing


def listing(folder: Path, paper: MainTextPaper, number: int) -> list[str]:
    text = paper.text
    base = f"papers/{paper.id}"
    lines = (folder / base / "paper.md").read_text(encoding="utf-8").splitlines()
    headings = [f"{i} {line[:100]}" for i, line in enumerate(lines, 1) if line.startswith(("# ", "## ", "### "))]
    body = f"- 正文：`{base}/paper.md`，{len(text.body):,} 字符"
    appendix = "- 附录：没有"
    if paper.source == "pdf":
        body += "。这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾，判断时可以跳过"
        appendix = "- 附录：没有单独的文件，见上一条"
    elif text.appendix:
        appendix = f"- 附录：`{base}/appendix.md`，{len(text.appendix):,} 字符，选读正文仍判断不出时才读"
    return [
        "",
        f"## {number}. {paper.id}",
        "",
        f"正文共 {len(lines)} 行。章节起始行如下。",
        *headings,
        "",
        paper.title,
        "",
        body,
        appendix,
        f"- 摘要筛选留下的问题：{paper.question or '没有'}",
    ]


def prepare(folder: Path, batch: list[MainTextPaper]) -> list[dict]:
    lines = ["# 这一份的论文", "", f"共 {len(batch)} 篇，按顺序判断。"]
    for i, paper in enumerate(batch, 1):
        paper.text.write(folder / "papers" / paper.id)
        lines.extend(listing(folder, paper, i))
    (folder / "papers.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return [{"id": p.id, "title": p.title, "question": p.question} for p in batch]


@task(persist_result=True, cache_policy=JUDGMENT_CACHE, retries=0)
def judge_main_text(
    batch: list[MainTextPaper],
    skill: Skill,
    model: str | Model,
    timeout: int,
    experiment: str | None,
    input_format: str,
    fallback: bool = True,
) -> list[MainTextJudgment]:
    def attempt(folder: Path, selected: Model):
        rows = judge(folder, prepare(folder, batch), skill, selected, timeout)
        return [JUDGMENT.validate_python(row) for row in rows]

    return run_with_fallback(model, FALLBACKS if fallback else (), attempt)


@flow(persist_result=True, retries=0)
@measured
def main_text_flow(
    papers: list[str] | list[MainTextPaper],
    skill: Skill,
    model: str | Model,
    grouping: Grouping,
    timeout: PositiveInt,
    experiment: str | None,
    input_format: str,
    fallback: bool = True,
    force: bool = False,
) -> MainTextRun:
    check_input_format(input_format, INPUT_FORMAT_VERSION)
    with agent_sessions(model):
        inputs, missing = prepare_main_text(papers)
        lengths = {p.id: len(p.text.body) for p in inputs} if grouping.max_chars else None
        batches = group(inputs, grouping, lengths)
        futures = [
            batch_task(judge_main_text, model, "Main Text", i, len(batches), len(batch), force=force).submit(
                batch, skill, model, timeout, experiment, input_format, fallback
            )
            for i, batch in enumerate(batches, 1)
        ]
        judged = collect(futures)
        return MainTextRun(
            id=UUID(flow_run.id),
            papers=inputs,
            model=model,
            grouping=grouping,
            missing=missing,
            results=[MainTextResult(paper=p, judgment=judged[p.id]) for p in inputs],
        )


def fixed_inputs(papers: object) -> TypeIs[list[MainTextPaper]]:
    return isinstance(papers, list) and all(isinstance(p, MainTextPaper) for p in papers)


def main_text(
    papers: list[str] | list[Paper] | list[MainTextPaper] | AbstractRun,
    *,
    skill: Skill | None = None,
    model: str | Model = "sonnet",
    grouping: Grouping = DEFAULT_GROUPING,
    timeout: int = 1800,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
) -> MainTextRun:
    if isinstance(papers, AbstractRun):
        papers = papers.passed
    if fixed_inputs(papers):
        inputs = list(papers)
    else:
        inputs = paper_names(papers)
    return main_text_flow(
        inputs,
        skill=freeze(skill, "main_text"),
        model=model,
        grouping=grouping,
        timeout=timeout,
        experiment=experiment,
        force=force,
        input_format=INPUT_FORMAT_VERSION,
        fallback=fallback,
    )
