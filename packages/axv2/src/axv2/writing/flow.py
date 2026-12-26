from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast
from uuid import UUID, uuid4

from prefect import flow, task
from prefect.cache_policies import INPUTS, NO_CACHE
from prefect.runtime import flow_run

from .. import glossary
from ..agent import Skill, agent_sessions, run_agent
from ..catalog import lookup
from ..full_text import prepare_paper
from ..glossary import Snapshot
from ..grouping import Grouping, group
from ..judgments import SKILLS
from ..main_text import MainTextRun
from ..notes import ReadingResult
from ..papers import ConversionError, Paper, PaperUnavailable, paper_names
from .models import INTERESTED, SKIM, Kind, ReadingPaper, ReadingRun, ReadingTaskConfig
from .workspace import prepare, result, serve_figure

type Inputs = list[str] | list[Paper] | list[ReadingPaper] | MainTextRun


@task(cache_policy=NO_CACHE, retries=0)
def prepare_reading(names: list[str], kind: Kind) -> tuple[list[ReadingPaper], dict[str, str]]:
    prepared = []
    missing = {}
    for record in lookup(names):
        try:
            p = prepare_paper(record.paper, record.title)
            prepared.append(ReadingPaper(**dict(p), kind=kind, abstract=record.abstract))
        except (PaperUnavailable, ConversionError) as exc:
            missing[record.id] = str(exc)
    return prepared, missing


def freeze(kind: Kind, config: ReadingTaskConfig) -> Skill:
    if config.skill is not None:
        return Skill(files=config.skill.files)
    root = SKILLS / "reading"
    files = Skill.load(root / kind).files
    for name in ("taste.md", "reader.md", "search.py"):
        files[name] = (root / name).read_text(encoding="utf-8")
    return Skill(files=files)


@task(
    task_run_name="reading-{batch[0].kind}-{batch[0].id}",
    persist_result=True,
    cache_policy=INPUTS - "snapshot" - "timeout",
    retries=0,
)
def write_batch(
    batch: list[ReadingPaper],
    skill: Skill,
    model: str,
    reviewer: str | None,
    timeout: int,
    snapshot: Snapshot,
    experiment: UUID | None,
    input_format: str,
) -> list[ReadingResult]:
    if input_format != "reading-v1":
        raise ValueError("Unsupported reading input format")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        figures = prepare(folder, batch, snapshot, reviewer)
        run_agent(
            folder,
            skill,
            model,
            timeout,
            allow_subagents=reviewer is not None,
            on_tick=(lambda: serve_figure(folder, figures)) if figures else None,
        )
        return [result(folder, p, snapshot, reviewer) for p in batch]


@flow(persist_result=False, retries=0)
def reading_flow(
    papers: list[ReadingPaper] | list[str],
    configs: dict[Kind, ReadingTaskConfig],
    snapshot: Snapshot,
    experiment: UUID | None,
) -> ReadingRun:
    missing = {}
    if papers and isinstance(papers[0], str):
        inputs, missing = prepare_reading([str(p) for p in papers], next(iter(configs)))
    else:
        inputs = [p for p in papers if isinstance(p, ReadingPaper)]
    paper_names([p.paper.name for p in inputs])
    for p in inputs:
        p.check_converter()
    futures = []
    with agent_sessions(*(c.model for c in configs.values())):
        for kind, cfg in configs.items():
            items = [p for p in inputs if p.kind == kind]
            if not items:
                continue
            lengths = None
            if cfg.grouping.max_chars:
                lengths = {}
                for p in items:
                    p.paper.fetch(p.source)
                    lengths[p.id] = len(p.text.body)
            skill = freeze(kind, cfg)
            for batch in group(items, cfg.grouping, lengths):
                excluded = tuple(f"examples/{p.id}." for p in batch)
                selected = Skill(files={k: v for k, v in skill.files.items() if not k.startswith(excluded)})
                futures.append(
                    write_batch.submit(
                        batch, selected, cfg.model, cfg.reviewer, cfg.timeout, snapshot, experiment, "reading-v1"
                    )
                )
        for f in futures:
            f.wait()
        results = {r.note.paper.name: r for f in futures for r in f.result()}
    return ReadingRun(UUID(flow_run.id), inputs, [results[p.paper.name] for p in inputs], missing)


def launch(
    papers: Inputs, configs: dict[Kind, ReadingTaskConfig], force: bool, snapshot: Snapshot | None
) -> ReadingRun:
    inputs: list[ReadingPaper] | list[str]
    if isinstance(papers, MainTextRun):
        selected = [r for r in papers if r.judgment.tier in configs]
        records = lookup([r.paper.paper.name for r in selected])
        inputs = []
        for row, record in zip(selected, records, strict=True):
            kind = row.judgment.tier
            if kind not in ("skim", "interested"):
                continue
            include = configs[kind].include_judgment
            inputs.append(
                ReadingPaper(
                    **row.paper.model_dump(exclude={"question"}),
                    kind=kind,
                    abstract=record.abstract,
                    summary=row.judgment.summary if include else None,
                    why=row.judgment.why if include else None,
                )
            )
    elif not isinstance(papers, list):
        raise TypeError("Pass MainTextRun or a list of papers")
    elif all(isinstance(p, ReadingPaper) for p in papers):
        inputs = [p for p in papers if isinstance(p, ReadingPaper)]
        if any(p.kind not in configs for p in inputs):
            raise ValueError("Fixed input kind does not match the requested writer")
    else:
        if len(configs) != 1:
            raise TypeError("Pass MainTextRun or ReadingPaper objects to reading()")
        if any(isinstance(p, ReadingPaper) for p in papers):
            raise TypeError("Do not mix ReadingPaper and other inputs")
        inputs = paper_names(cast(list[str] | list[Paper], papers))
    return reading_flow(
        inputs, configs, snapshot if snapshot is not None else glossary.snapshot(), uuid4() if force else None
    )


def reading(
    papers: MainTextRun | list[ReadingPaper],
    *,
    skim: ReadingTaskConfig = SKIM,
    interested: ReadingTaskConfig = INTERESTED,
    force: bool = False,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    return launch(papers, {"skim": skim, "interested": interested}, force, snapshot)


def write_skim_note(
    papers: Inputs,
    *,
    model: str = SKIM.model,
    skill: Skill | None = None,
    grouping: Grouping = SKIM.grouping,
    timeout: int = SKIM.timeout,
    reviewer: str | None = SKIM.reviewer,
    include_judgment: bool = SKIM.include_judgment,
    force: bool = False,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    config = ReadingTaskConfig(
        model=model,
        skill=skill,
        grouping=grouping,
        timeout=timeout,
        reviewer=reviewer,
        include_judgment=include_judgment,
    )
    return launch(papers, {"skim": config}, force, snapshot)


def write_interested_note(
    papers: Inputs,
    *,
    model: str = INTERESTED.model,
    skill: Skill | None = None,
    grouping: Grouping = INTERESTED.grouping,
    timeout: int = INTERESTED.timeout,
    reviewer: str | None = INTERESTED.reviewer,
    include_judgment: bool = INTERESTED.include_judgment,
    force: bool = False,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    config = ReadingTaskConfig(
        model=model,
        skill=skill,
        grouping=grouping,
        timeout=timeout,
        reviewer=reviewer,
        include_judgment=include_judgment,
    )
    return launch(papers, {"interested": config}, force, snapshot)
