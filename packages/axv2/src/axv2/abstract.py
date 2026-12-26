from dataclasses import dataclass
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from prefect import flow, task, unmapped
from prefect.cache_policies import INPUTS, RUN_ID
from prefect.runtime import flow_run
from pydantic import BaseModel, PositiveInt

from .agent import Skill, agent_sessions
from .catalog import Record, announced, lookup
from .grouping import Grouping, group
from .judgments import JUDGMENT_CACHE, check_input_format, collect, freeze, judge
from .papers import Paper, paper_names
from .skills.abstract.schema import JUDGMENT
from .skills.abstract.schema import AnyJudgment as AbstractJudgment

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
    model: str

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


@task(task_run_name="abstract-{batch[0].id}", persist_result=True, cache_policy=JUDGMENT_CACHE, retries=0)
def judge_abstract(
    batch: list[Record], skill: Skill, model: str, timeout: int, experiment: UUID | None, input_format: str
) -> list[AbstractJudgment]:
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        rows = judge(folder, prepare(folder, batch), skill, model, timeout)
        return [JUDGMENT.validate_python(row) for row in rows]


@flow(persist_result=True, retries=0)
def abstract_flow(
    papers: date | list[str],
    skill: Skill,
    model: str,
    grouping: Grouping,
    timeout: PositiveInt,
    experiment: UUID | None,
    input_format: str,
) -> AbstractRun:
    check_input_format(input_format, INPUT_FORMAT_VERSION)
    with agent_sessions(model):
        records = prepare_abstract(papers)
        lengths = {p.id: len(paper_text(p)) for p in records} if grouping.max_chars else None
        batches = group(records, grouping, lengths)
        futures = judge_abstract.map(
            batches,
            skill=unmapped(skill),
            model=model,
            timeout=timeout,
            experiment=experiment,
            input_format=input_format,
        )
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
    model: str = "sonnet",
    grouping: Grouping = DEFAULT_GROUPING,
    timeout: int = 900,
    force: bool = False,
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
        experiment=uuid4() if force else None,
        input_format=INPUT_FORMAT_VERSION,
    )
