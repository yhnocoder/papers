import argparse
import shutil
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from axv.common.environment import Environment
from axv.common.errors import UsageError
from axv.common.exits import EXIT_CODES_HELP
from axv.common.help import DescribedHelpFormatter, filled
from axv.papers.config import cache_folder
from axv.papers.figures import figures_in, obtained_figures
from axv.pipeline.compose import STAGE
from axv.pipeline.compose.assembly import EDITION, Caches, Composed, assembler, described
from axv.pipeline.compose.day import Day, DayRuns, Translated, day_of
from axv.pipeline.compose.feedback import current_tiers, last_seq, source_of
from axv.pipeline.compose.plan import ABSTRACTS_FILE, GUIDED, GUIDES_FILE, PLAN_FILE, TERMS_FILE, glossary_terms, plan_of, previous_of, work_of
from axv.pipeline.compose.step import CHUNK_SIZE, FEEDBACK, day_runs
from axv.pipeline.reading.step import GLOSSARY, GLOSSARY_FILE
from axv.pipeline.runtime.agents.chunks import kept_skill
from axv.pipeline.runtime.agents.judge import Agent, find_agentrun, guideline_problems, install_python
from axv.pipeline.runtime.agents.lock import locked
from axv.pipeline.runtime.agents.skills import SKILLS, copied_skill, keep_skill
from axv.pipeline.runtime.command import (
    Judged,
    Request,
    RunCommandError,
    Scope,
    announce,
    based_on,
    cached_file,
    common_options,
    dry_run,
    given_of,
    given_path,
    judge_step,
    kept_choices,
    kept_steps,
    now,
    read_described,
    request_of,
    resumed_of,
    scope_text,
    sha256_of,
    sum_up,
    write_described,
)
from axv.pipeline.runtime.config import Settings
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.publishing import published_at_end
from axv.pipeline.runtime.results import CODE, FROM, INPUTS
from axv.pipeline.runtime.runs import (
    Run,
    json_text,
    jsonl_text,
    new_run,
    read_json,
    read_jsonl,
    recorded,
    referenced,
    removed_unless_whole,
    section,
    write_whole,
)
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.runtime.summary import SUMMARY
from axv.pipeline.translate.step import pdf_key
from axv.pipeline.versions import VERSION

BORROWED = (SKILLS / "reading" / "note.py",)
DESCRIPTION = "Write the guides of the day, merge the new terms into the glossary, translate the Related abstracts, and put the edition together."
FORMS = """\
  DATE           the whole day: the current results of Abstract, Main text,
                 Curate, Reading and Translate of DATE; Compose takes no ids
                 and no papers outside any day
"""
EPILOG = f"""\
what it does:
  It reads the current results of the day and the feedback of the reader. A
  paper's tier is the last tier its feedback gives, or else the tier of the
  pipeline.

  The guide of each of Featured, Interested and Related is written again
  only when its papers differ from the papers of the guide an earlier
  compose run of DATE wrote; --rewrite writes the named guides again even so.
  One agent writes the guides of Featured and Interested from the notes of
  their papers, and merges the terms the notes coined that mean the same as
  another. Another agent writes the guide of Related from the summaries and
  abstracts of its papers. Other agents translate into Chinese the abstracts
  of the Related papers that no earlier run translated. The agents work at
  once. Then axv puts the edition of DATE together: edition.json, and the
  figures of the notes as PNG.

  A run that stops goes on with --resume. A new run of DATE also takes up
  what the agents of earlier runs finished, and writes only the rest.

where the results go:
  dir in the [pipeline] section of the config (~/.cache/axv without it) holds
  {STAGE}/. A run is {STAGE}/runs/date-DATE/RUN/ there. In {STAGE}/ of the run,
  {GUIDES_FILE} holds the guides and their papers, {TERMS_FILE} the merged
  terms and better definitions for the reader to weigh, {ABSTRACTS_FILE} the
  Chinese abstracts, and {GLOSSARY_FILE} the glossary after the merge, which
  also replaces the glossary the run read. {EDITION}/ of the run is the edition,
  laid out as editions/DATE/ will be in the bucket.

"""


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    step = flow.commands[STAGE][0]
    parser = commands.add_parser(
        STAGE,
        help="write the guides and put the edition together",
        description=filled(
            "Write the guides of the day, merge the new terms into the glossary, translate the Related abstracts, and put the edition together."
        ),
        epilog=scope_text(FORMS, f"Each run keeps in {INPUTS} the result of each\n  stage it read.\n") + "\n" + EPILOG + EXIT_CODES_HELP,
        formatter_class=DescribedHelpFormatter,
    )
    common_options(
        parser,
        STAGE,
        agents=True,
        publish="; the edition goes to editions/DATE/ and the merged glossary to the bucket",
        scope=Scope("DATE", "the day to put together"),
    )
    parser.add_argument("--rewrite", nargs="+", choices=GUIDED, default=[], metavar="TIER", help=f"write these guides again: {', '.join(GUIDED)}")
    for skill in step.skills:
        parser.add_argument(
            f"--{skill.name}-model",
            dest=skill.model_key,
            metavar="NAME",
            help=f"the model of the agents for {skill.name}; otherwise {skill.model_key} in [{STAGE}] of the config, then {skill.model}",
        )
    for each in step.files:
        default = f", then ~/.cache/axv/{each.cached}" if each.cached else ""
        parser.add_argument(f"--{each.name}", type=Path, metavar="FILE", help=f"{each.help}; otherwise {each.name} in [{STAGE}] of the config{default}")
    parser.set_defaults(run=partial(run_compose, flow, step))


def chosen_of(request: Request, step: Step) -> dict[str, Any]:
    options, settings, environment = request.options, request.settings, request.environment
    configured = settings.steps[step.name]
    glossary = given_path(environment, options.glossary) or configured.files[GLOSSARY]
    cached_file(request, glossary, next(each for each in step.files if each.name == GLOSSARY))
    feedback = given_path(environment, options.feedback) or configured.files[FEEDBACK]
    if missing := [str(path) for path in (glossary, feedback) if path is not None and not path.is_file()]:
        raise RunCommandError(f"no such file: {', '.join(missing)}")
    chosen: dict[str, Any] = {key: str(path) for key, path in configured.instructions.items()}
    chosen |= {skill.model_key: getattr(options, skill.model_key) or configured.models[skill.name] for skill in step.skills}
    chosen |= {CHUNK_SIZE: configured.sizes[CHUNK_SIZE], GLOSSARY: str(glossary), f"{GLOSSARY}_sha256": sha256_of(Path(str(glossary)))}
    chosen |= {FEEDBACK: None if feedback is None else str(feedback), "rewrite": options.rewrite}
    return chosen


def keep_skills(part: Run, step: Step, chosen: dict[str, Any]) -> None:
    for skill in step.skills:
        kept = kept_skill(part, skill.name)
        instructions = Path(chosen[skill.key])
        keep_skill(STAGE, skill.name, kept, None, instructions)
        for path in BORROWED:
            shutil.copy(path, kept / path.name)
        if problems := guideline_problems(kept, None, instructions):
            raise RunCommandError("; ".join(problems))
        chosen[f"{skill.key}_sha256"] = sha256_of(instructions)


RENDERINGS = "renderings"


def held_elsewhere(settings: Settings) -> Callable[[Translated], bool]:
    def held(translated: Translated) -> bool:
        return settings.remote is not None and settings.remote.translations.has(pdf_key({"id": translated.paper, VERSION: translated.version}))

    return held


def obtain_note_figures(day: Day, tiers: Mapping[str, str], config: Path | None, environment: Environment) -> None:
    shown = [noted for noted in day.notes.values() if tiers.get(noted.paper) == noted.tier]
    figures = [figure for noted in shown for figure in figures_in(noted.path.read_text(encoding="utf-8"), str(noted.path))]
    _obtained, missed = obtained_figures(figures, config, environment)
    if missed:
        reasons = ", ".join(f"{url} ({why})" for url, why in missed.items())
        environment.stderr.write(f"Could not obtain {counted(len(missed), 'figure')} the notes show: {reasons}\n")


@dataclass(frozen=True, slots=True)
class Assembling:
    tiers: Mapping[str, str]
    feedback_seq: int
    caches: Caches


def put_together(day: Day, part: Run, run: Run, assembling: Assembling, built_at: datetime) -> dict[str, Any]:
    kept = read_json(part.result / GUIDES_FILE)
    composed = Composed(
        tiers=assembling.tiers,
        feedback_seq=assembling.feedback_seq,
        guides={tier: None if guide is None else guide["text"] for tier, guide in kept.items()},
        abstracts_zh={row["id"]: row["abstract_zh"] for row in read_jsonl(part.result / ABSTRACTS_FILE)},
        term_ids=read_json(part.result / TERMS_FILE)["ids"],
        glossary={term["id"]: term for term in read_json(part.result / GLOSSARY_FILE)["terms"]},
        sources={**day.sources, STAGE: sorted({run.name, *(guide["run"] for guide in kept.values() if guide)})},
        built_at=built_at,
    )
    folder = run.result / EDITION
    return described(assembler()(day, composed, folder, assembling.caches), recorded(folder, run.folder))


@dataclass(frozen=True, slots=True)
class Opened:
    run: Run
    described: Mapping[str, Any]
    day: Day
    tiers: Mapping[str, str]
    feedback_seq: int


def inputs_of(request: Request, runs: DayRuns) -> list[dict[str, Any]]:
    results, steps = request.results, request.flow.steps
    return [{"step": name, FROM: {name: results.reference(run, steps[name])}} for name, run in runs.named().items() if run is not None]


def runs_read(run: Run) -> DayRuns:
    held = {row["step"]: referenced(section(row, FROM)[row["step"]]["run"], run.folder) for row in read_jsonl(run.part(STAGE).result / INPUTS)}
    return DayRuns(
        abstract=held["abstract"],
        main_text=held["main-text"],
        curate=held["curate"],
        reading=held.get("reading"),
        translate=held.get("translate"),
    )


def started(request: Request, step: Step) -> Opened:
    options, settings, environment, asked = request.options, request.settings, request.environment, request.asked
    runs = day_runs(given_of(request))
    date = str(asked.day)
    base = based_on(request, step)
    day = replace(day_of(date, runs), elsewhere=held_elsewhere(settings))
    chosen = chosen_of(request, step)
    feedback = source_of(Path(chosen[FEEDBACK]) if chosen[FEEDBACK] else None).read()
    tiers = current_tiers({paper["id"]: day.pipeline_tier(paper["id"]) for paper in day.papers}, feedback)
    glossary = glossary_terms(Path(chosen[GLOSSARY]))
    plan = plan_of(day, tiers, previous_of(settings.folder, day.date), {term["id"]: term for term in glossary}, options.rewrite)
    began = now(environment)
    run = new_run(settings.folder, STAGE, asked.label, began)
    part = run.part(step.name)
    announce(run, "Started", environment)
    with removed_unless_whole(run):
        run.work.mkdir(parents=True)
        keep_skills(part, step, chosen)
        described = {**asked.source, "steps": [step.name], "extra": options.extra, "started_at": began.isoformat(timespec="seconds"), CODE: environment.code()}
        described |= {"papers": len(day.papers)}
        described[step.name] = kept_choices(step, chosen) | base
        write_described(run, described, [step])
        held = {**plan.as_json(), "tiers": tiers, "feedback_seq": last_seq(feedback), "glossary": glossary}
        (part.result / PLAN_FILE).write_text(json_text(held), encoding="utf-8")
        step.prepare(part, work_of(day, plan), chosen, given_of(request))
        (part.result / INPUTS).write_text(jsonl_text(inputs_of(request, runs)), encoding="utf-8")
    return Opened(run, described, day, tiers, last_seq(feedback))


def resumed(request: Request, step: Step) -> Opened:
    options, settings = request.options, request.settings
    kept_options = ("rewrite", *(skill.model_key for skill in step.skills), *(each.name for each in step.files))
    if kept := [name for name in kept_options if getattr(options, name)]:
        raise UsageError(f"a resumed run keeps what it was started with, so leave out {', '.join('--' + name.replace('_', '-') for name in kept)}")
    run = resumed_of(request)
    kept_steps(request, run)
    described = read_described(run, [step])
    held = read_json(run.part(step.name).result / PLAN_FILE)
    announce(run, "Going on with", request.environment)
    day = replace(day_of(described["date"], runs_read(run)), elsewhere=held_elsewhere(settings))
    return Opened(run, described, day, held["tiers"], held["feedback_seq"])


def run_compose(flow: Flow, step: Step, options: argparse.Namespace, environment: Environment) -> int:
    request = request_of(flow, [step], options, environment)
    if request.asked.day is None or request.asked.ids:
        raise UsageError("Compose puts a whole day together: name DATE alone")
    if options.dry_run:
        chosen_of(request, step)
        return dry_run(request)
    settings = request.settings
    executable = find_agentrun(environment.variables)
    opened = resumed(request, step) if request.resumed is not None else started(request, step)
    run, day, part = opened.run, opened.day, opened.run.part(step.name)
    chosen = opened.described[step.name]
    caches = Caches(cache_folder(None, options.config, environment), environment.cache / RENDERINGS)
    assembling = Assembling(opened.tiers, opened.feedback_seq, caches)
    with locked(run, now(environment)):
        judged = Judged(run, opened.described)
        with tempfile.TemporaryDirectory(prefix="axv-compose-") as scratch:
            python = install_python(Path(scratch) / "bin")
            timeout = settings.steps[step.name].timeout
            agents = {
                skill.name: Agent(executable, chosen[skill.model_key], opened.described.get("extra"), timeout, python, copied_skill(STAGE), subagents=False)
                for skill in step.skills
            }
            report, judged.signal = judge_step(step, part, environment, agents, options.concurrency or settings.concurrency)
        judged.reports[step.name] = report
        if (part.result / GLOSSARY_FILE).is_file():
            write_whole(Path(chosen[GLOSSARY]), (part.result / GLOSSARY_FILE).read_text(encoding="utf-8"))
        if report["complete"]:
            obtain_note_figures(day, opened.tiers, options.config, environment)
            report["statistics"]["edition"] = put_together(day, part, run, assembling, now(environment))
            write_whole(part.result / SUMMARY, json_text(report))
        code = sum_up(flow, judged, [step], environment, None)
        if options.publish:
            published_at_end(request, run, [step])
        return code
