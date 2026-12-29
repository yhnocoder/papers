from dataclasses import dataclass
from datetime import date
from pathlib import Path
from uuid import UUID

from prefect import flow, task
from prefect.cache_policies import INPUTS, RUN_ID
from prefect.runtime import flow_run
from pydantic import BaseModel, PositiveInt

from .agent import FALLBACKS, Model, Skill, agent_sessions, batch_task, run_with_fallback
from .catalog import Record, announced, lookup
from .grouping import Grouping, group
from .judgments import JUDGMENT_CACHE, check_input_format, collect, freeze, judge
from .papers import Paper, paper_names
from .skills.abstract.schema import JUDGMENT
from .skills.abstract.schema import AnyJudgment as AbstractJudgment
from .usage import measured

DEFAULT_GROUPING = Grouping(max_papers=100)
INPUT_FORMAT_VERSION = "abstract-v1"
PAGE_SIZE = 20


class AbstractResult(BaseModel):
    paper: Paper
    judgment: AbstractJudgment


@dataclass(frozen=True)
class AbstractRun:
    id: UUID
    papers: list[Paper]
    results: list[AbstractResult]
    grouping: Grouping
    model: str | Model

    @property
    def passed(self) -> list[Paper]:
        return [r.paper for r in self.results if r.judgment.interest in ("beyond", "cannot_judge")]

    def __iter__(self):
        return iter(self.results)

    def __len__(self):
        return len(self.results)

    def __getitem__(self, index):
        return self.results[index]


def paper_text(paper: Record) -> str:
    details = [
        f"## {paper.id}",
        f"**{paper.title}**",
        f"作者：{paper.authors}" if paper.authors else None,
        f"分类：{', '.join(paper.cats)}" if paper.cats else None,
        f"comment：{paper.comments}" if paper.comments else None,
        paper.abstract,
    ]
    return "\n\n".join(filter(None, details))


def prepare(folder: Path, batch: list[Record]) -> list[dict]:
    pages = folder / "pages"
    pages.mkdir()
    for i, start in enumerate(range(0, len(batch), PAGE_SIZE), 1):
        text = "\n\n".join(paper_text(p) for p in batch[start : start + PAGE_SIZE])
        (pages / f"{i:02d}.md").write_text(text + "\n", encoding="utf-8")
    return [p.model_dump(exclude={"version"}) for p in batch]


@task(persist_result=True, cache_policy=RUN_ID + INPUTS, retries=0)
def prepare_abstract(papers: date | list[str]) -> list[Record]:
    return announced(papers) if isinstance(papers, date) else lookup(papers)


@task(persist_result=True, cache_policy=JUDGMENT_CACHE, retries=0)
def judge_abstract(
    batch: list[Record],
    skill: Skill,
    model: str | Model,
    timeout: int,
    experiment: str | None,
    input_format: str,
    fallback: bool = True,
) -> list[AbstractJudgment]:
    def attempt(folder: Path, selected: Model):
        rows = judge(folder, prepare(folder, batch), skill, selected, timeout)
        return [JUDGMENT.validate_python(row) for row in rows]

    return run_with_fallback(model, FALLBACKS if fallback else (), attempt)


@flow(persist_result=True, retries=0)
@measured
def abstract_flow(
    papers: date | list[str],
    skill: Skill,
    model: str | Model,
    grouping: Grouping,
    timeout: PositiveInt,
    experiment: str | None,
    input_format: str,
    fallback: bool = True,
    force: bool = False,
) -> AbstractRun:
    check_input_format(input_format, INPUT_FORMAT_VERSION)
    with agent_sessions(model):
        records = prepare_abstract(papers)
        lengths = {p.id: len(paper_text(p)) for p in records} if grouping.max_chars else None
        batches = group(records, grouping, lengths)
        futures = [
            batch_task(judge_abstract, model, "Abstract", i, len(batches), len(batch), force=force).submit(
                batch, skill, model, timeout, experiment, input_format, fallback
            )
            for i, batch in enumerate(batches, 1)
        ]
        judged = collect(futures)
        inputs = [p.paper for p in records]
        return AbstractRun(
            id=UUID(flow_run.id),
            papers=inputs,
            model=model,
            grouping=grouping,
            results=[AbstractResult(paper=p, judgment=judged[p.id]) for p in inputs],
        )


def abstract(
    papers: date | str | list[str] | list[Paper],
    *,
    skill: Skill | None = None,
    model: str | Model = "sonnet",
    grouping: Grouping = DEFAULT_GROUPING,
    timeout: int = 900,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
) -> AbstractRun:
    if isinstance(papers, str):
        papers = date.fromisoformat(papers)
    inputs = papers if isinstance(papers, date) else paper_names(papers)
    return abstract_flow(
        inputs,
        skill=freeze(skill, "abstract"),
        model=model,
        grouping=grouping,
        timeout=timeout,
        experiment=experiment,
        force=force,
        input_format=INPUT_FORMAT_VERSION,
        fallback=fallback,
    )
