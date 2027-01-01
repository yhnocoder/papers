from pathlib import Path
from typing import cast
from uuid import UUID

from prefect import flow, task
from prefect.cache_policies import INPUTS, NO_CACHE
from prefect.runtime import flow_run

from .. import glossary
from ..agent import Model, Skill, agent_sessions, batch_task, ensure_limit, run_agent, run_with_fallback
from ..catalog import lookup
from ..feature_progress import report, writing_stage
from ..full_text import prepare_paper
from ..glossary import Snapshot
from ..grouping import Grouping, group
from ..judgments import SKILLS
from ..main_text import MainTextRun
from ..notes import ReadingResult
from ..papers import ConversionError, Paper, PaperUnavailable, paper_names
from ..usage import measured
from .models import FEATURED, INTERESTED, READING_FALLBACKS, SKIM, Kind, ReadingPaper, ReadingRun, ReadingTaskConfig
from .workspace import ReadingBatch, prepare, serve_figure

type Inputs = list[str] | list[Paper] | list[ReadingPaper] | MainTextRun

READING_LIMITS = {"skim": 2, "interested": 4}


@task(cache_policy=NO_CACHE, retries=0)
def prepare_reading(names: list[str], kind: Kind) -> tuple[list[ReadingPaper], dict[str, str]]:
    prepared = []
    missing = {}
    for record in lookup(names):
        try:
            p, _ = prepare_paper(record.paper, record.title)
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
        if name not in files:
            files[name] = (root / name).read_text(encoding="utf-8")
    files["taste.md"] = (root / "title.md").read_text(encoding="utf-8") + "\n" + files["taste.md"]
    return Skill(files=files)


def writing_key(context, inputs):
    model = inputs["model"]
    params = dict(inputs, runtime=model.runtime, model=model.name, reviewer=model.reader)
    if model.effort:
        params["effort"] = model.effort
    if roles := {k: v for k, v in model.roles if k != "reader"}:
        params["roles"] = roles
    return (INPUTS - "snapshot" - "timeout" - "fallbacks").compute_key(context, params, {})


@task(persist_result=True, cache_key_fn=writing_key, retries=0)
def write_batch(
    batch: list[ReadingPaper],
    skill: Skill,
    model: Model,
    fallbacks: tuple[Model, ...],
    timeout: int,
    snapshot: Snapshot,
    experiment: str | None,
    input_format: str,
) -> list[ReadingResult]:
    if input_format != "reading-v1":
        raise ValueError("Unsupported reading input format")

    def attempt(folder: Path, selected: Model):
        reviewer = selected.reader
        figures = prepare(folder, batch, snapshot, reviewer)
        files = ["note.md", "draft.md", "terms.json"]
        if reviewer:
            files.append("reader-report.md")
        if batch[0].kind == "interested":
            files.append("process.md")
        inputs = ReadingBatch(papers=batch, snapshot=snapshot, reviewer=reviewer)
        featured = batch[0].kind == "featured"
        stage = ""

        def tick():
            nonlocal stage
            if figures:
                serve_figure(folder, figures)
            if featured:
                current = writing_stage(folder / "notes" / batch[0].id, bool(reviewer))
                if current != stage:
                    stage = current
                    report(stage)

        try:
            run_agent(
                folder,
                skill,
                selected,
                timeout,
                expect=[f"notes/{paper.id}/{file}" for paper in batch for file in files],
                allow_web=batch[0].kind == "featured",
                on_tick=tick if figures or featured else None,
            )
            if featured:
                report("checking")
            return inputs.check(folder)
        except Exception as exc:
            try:
                inputs.preserve(folder)
            except OSError as error:
                exc.add_note(f"Failed to preserve reading drafts: {error}")
            raise

    return run_with_fallback(model, fallbacks, attempt)


@flow(persist_result=False, retries=0)
@measured
def reading_flow(
    papers: list[ReadingPaper] | list[str],
    configs: dict[Kind, ReadingTaskConfig],
    snapshot: Snapshot,
    experiment: str | None,
    force: bool = False,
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
            writer = write_batch
            if kind in READING_LIMITS:
                tag = f"axv2-reading-{kind}"
                ensure_limit(f"tag:{tag}", READING_LIMITS[kind])
                writer = write_batch.with_options(tags=[tag])
            lengths = None
            if cfg.grouping.max_chars:
                lengths = {}
                for p in items:
                    p.paper.fetch(p.source)
                    lengths[p.id] = len(p.text.body)
            skill = freeze(kind, cfg)
            batches = group(items, cfg.grouping, lengths)
            for i, batch in enumerate(batches, 1):
                excluded = tuple(f"examples/{p.id}." for p in batch)
                selected = Skill(files={k: v for k, v in skill.files.items() if not k.startswith(excluded)})
                futures.append(
                    batch_task(writer, cfg.model, kind.title(), i, len(batches), len(batch), force=force).submit(
                        batch,
                        selected,
                        cfg.model,
                        cfg.fallbacks,
                        cfg.timeout,
                        snapshot,
                        experiment,
                        "reading-v1",
                    )
                )
        for f in futures:
            f.wait()
        results = {r.note.paper.name: r for f in futures for r in f.result()}
    return ReadingRun(UUID(flow_run.id), inputs, [results[p.paper.name] for p in inputs], missing)


def launch(
    papers: Inputs,
    configs: dict[Kind, ReadingTaskConfig],
    force: bool,
    snapshot: Snapshot | None,
    fallback: bool,
    experiment: str | None,
) -> ReadingRun:
    if not fallback:
        configs = {k: c.with_(fallbacks=()) for k, c in configs.items()}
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
        inputs, configs, snapshot if snapshot is not None else glossary.snapshot(), experiment, force=force
    )


def reading(
    papers: MainTextRun | list[ReadingPaper],
    *,
    skim: ReadingTaskConfig = SKIM,
    interested: ReadingTaskConfig = INTERESTED,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    return launch(papers, {"skim": skim, "interested": interested}, force, snapshot, fallback, experiment)


def write_skim_note(
    papers: Inputs,
    *,
    model: Model = SKIM.model,
    skill: Skill | None = None,
    grouping: Grouping = SKIM.grouping,
    timeout: int = SKIM.timeout,
    fallbacks: tuple[Model, ...] = READING_FALLBACKS,
    include_judgment: bool = SKIM.include_judgment,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    config = ReadingTaskConfig(
        model=model,
        skill=skill,
        grouping=grouping,
        timeout=timeout,
        fallbacks=fallbacks,
        include_judgment=include_judgment,
    )
    return launch(papers, {"skim": config}, force, snapshot, fallback, experiment)


def write_interested_note(
    papers: Inputs,
    *,
    model: Model = INTERESTED.model,
    skill: Skill | None = None,
    grouping: Grouping = INTERESTED.grouping,
    timeout: int = INTERESTED.timeout,
    fallbacks: tuple[Model, ...] = READING_FALLBACKS,
    include_judgment: bool = INTERESTED.include_judgment,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
    snapshot: Snapshot | None = None,
) -> ReadingRun:
    config = ReadingTaskConfig(
        model=model,
        skill=skill,
        grouping=grouping,
        timeout=timeout,
        fallbacks=fallbacks,
        include_judgment=include_judgment,
    )
    return launch(papers, {"interested": config}, force, snapshot, fallback, experiment)


def write_featured_note(
    paper: Paper | str,
    *,
    config: ReadingTaskConfig = FEATURED,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
    snapshot: Snapshot | None = None,
) -> ReadingResult:
    inputs = [paper.name if isinstance(paper, Paper) else paper]
    run = launch(inputs, {"featured": config}, force, snapshot, fallback, experiment)
    if run.missing:
        raise PaperUnavailable(next(iter(run.missing.values())))
    return run.results[0]
