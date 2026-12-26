from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from prefect import flow, task, unmapped
from prefect.cache_policies import INPUTS, RUN_ID
from prefect.runtime import flow_run
from pydantic import BaseModel, PositiveInt
from typing_extensions import TypeIs

from .abstract import AbstractRun
from .agent import Skill, agent_sessions
from .catalog import lookup
from .full_text import FullTextPaper, prepare_paper
from .grouping import Grouping, group
from .judgments import JUDGMENT_CACHE, check_input_format, collect, freeze, judge
from .papers import ConversionError, Paper, PaperUnavailable, paper_names
from .skills.main_text.schema import JUDGMENT
from .skills.main_text.schema import AnyJudgment as MainTextJudgment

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
    model: str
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
    if fixed_inputs(papers):
        paper_names([p.paper.name for p in papers])
        for p in papers:
            p.check_converter()
            p.paper.fetch(p.source)
        return papers, {}
    inputs = []
    missing = {}
    for record in lookup(paper_names(papers)):
        try:
            full = prepare_paper(record.paper, record.title)
            inputs.append(MainTextPaper(**full.model_dump()))
        except (PaperUnavailable, ConversionError) as error:
            missing[record.id] = str(error)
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


@task(task_run_name="main_text-{batch[0].id}", persist_result=True, cache_policy=JUDGMENT_CACHE, retries=0)
def judge_main_text(
    batch: list[MainTextPaper],
    skill: Skill,
    model: str,
    timeout: int,
    experiment: UUID | None,
    input_format: str,
) -> list[MainTextJudgment]:
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        rows = judge(folder, prepare(folder, batch), skill, model, timeout)
        return [JUDGMENT.validate_python(row) for row in rows]


@flow(persist_result=True, retries=0)
def main_text_flow(
    papers: list[str] | list[MainTextPaper],
    skill: Skill,
    model: str,
    grouping: Grouping,
    timeout: PositiveInt,
    experiment: UUID | None,
    input_format: str,
) -> MainTextRun:
    check_input_format(input_format, INPUT_FORMAT_VERSION)
    with agent_sessions(model):
        inputs, missing = prepare_main_text(papers)
        lengths = {p.id: len(p.text.body) for p in inputs} if grouping.max_chars else None
        batches = group(inputs, grouping, lengths)
        futures = judge_main_text.map(
            batches,
            skill=unmapped(skill),
            model=model,
            timeout=timeout,
            experiment=experiment,
            input_format=input_format,
        )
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
    model: str = "sonnet",
    grouping: Grouping = DEFAULT_GROUPING,
    timeout: int = 1800,
    force: bool = False,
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
        experiment=uuid4() if force else None,
        input_format=INPUT_FORMAT_VERSION,
    )
