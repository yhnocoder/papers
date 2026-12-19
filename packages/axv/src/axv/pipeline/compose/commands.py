import argparse
import shutil
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path
from typing import Any

from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.papers.config import cache_folder
from axv.papers.target import TargetError
from axv.pipeline.compose import STAGE
from axv.pipeline.compose.assembly import EDITION, Caches, Composed, assembler, described
from axv.pipeline.compose.day import Day, day_of
from axv.pipeline.compose.feedback import current_tiers, last_seq, source_of
from axv.pipeline.compose.plan import ABSTRACTS_FILE, GUIDED, GUIDES_FILE, PLAN_FILE, TERMS_FILE, glossary_terms, plan_of, previous_of, work_of
from axv.pipeline.compose.step import CHUNK_SIZE, FEEDBACK, ComposeError
from axv.pipeline.reading.step import GLOSSARY, GLOSSARY_FILE
from axv.pipeline.runtime.agents.chunks import kept_skill
from axv.pipeline.runtime.agents.judge import Agent, find_agentrun, guideline_problems, install_python
from axv.pipeline.runtime.agents.lock import locked
from axv.pipeline.runtime.agents.skills import SKILLS, copied_skill, keep_skill
from axv.pipeline.runtime.asked import Asked
from axv.pipeline.runtime.asked import day_of as parsed_day
from axv.pipeline.runtime.command import (
    EXIT_USAGE,
    Judged,
    Request,
    RunCommandError,
    announce,
    given_path,
    judge_step,
    now,
    positive,
    sha256_of,
    source_origin,
    sum_up,
)
from axv.pipeline.runtime.config import Settings, read_settings
from axv.pipeline.runtime.runs import (
    RUN,
    Run,
    json_text,
    located,
    located_paths,
    new_run,
    read_json,
    read_jsonl,
    recorded,
    recorded_paths,
    removed_unless_whole,
    write_whole,
)
from axv.pipeline.runtime.step import Flow, Given, Step
from axv.pipeline.runtime.summary import SUMMARY

BORROWED = (SKILLS / "reading" / "note.py",)
EPILOG = f"""\
what it does:
  For DATE, it reads the latest run whose Curate step judged every paper (or
  the run --from names), the Recall runs that run went on from, every Reading
  and Translate run of DATE, and the feedback of the reader. A paper's tier
  is the last tier its feedback gives, or else the tier of the pipeline.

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
        help="after reading and translate: write the guides of the day and put its edition together",
        description="Write the guides of the day, merge the new terms into the glossary, translate the Related abstracts, and put the edition together.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    parser.add_argument("date", metavar="DATE", help="the day of a batch, written YYYY-MM-DD or YYYYMMDD")
    parser.add_argument(
        "--from",
        dest="source_run",
        metavar="RUN",
        help="the run whose Curate step gives the tiers: curate/LABEL/RUN, LABEL/RUN or RUN alone when no other run has that name, or the folder of the run",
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
    parser.add_argument("--resume", metavar="RUN", help="go on with this earlier run of DATE, named as when it started")
    parser.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in [pipeline] of the config")
    parser.set_defaults(run=partial(run_compose, flow, step))


def asked_day(text: str) -> Asked:
    return Asked(parsed_day(text), [])


def chosen_of(step: Step, options: argparse.Namespace, settings: Settings, environment: Environment) -> dict[str, Any]:
    configured = settings.steps[step.name]
    glossary = given_path(environment, options.glossary) or configured.files[GLOSSARY]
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


def started(request: Request, step: Step, asked: Asked) -> Opened:
    options, settings, environment = request.options, request.settings, request.environment
    origin = source_origin(request, step)
    if origin is None or asked.day is None:
        raise ComposeError("Compose puts together the day of a run whose Curate step judged every paper, and none was found")
    day = day_of(origin, asked.day.isoformat())
    chosen = chosen_of(step, options, settings, environment)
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
        described = {**asked.source, "steps": [step.name], "extra": None}
        described |= {"started_at": began.isoformat(timespec="seconds"), "papers": len(day.papers), "from": recorded(origin, run.folder)}
        described[step.name] = recorded_paths(chosen, step.path_names, run.folder)
        (run.result / RUN).write_text(json_text(described), encoding="utf-8")
        held = {**plan.as_json(), "tiers": tiers, "feedback_seq": last_seq(feedback), "glossary": glossary}
        (part.result / PLAN_FILE).write_text(json_text(held), encoding="utf-8")
        step.prepare(part, work_of(day, plan), chosen, Given(asked, options.config, environment, origin))
    return Opened(run, described, day, tiers, last_seq(feedback))


def resumed(request: Request, step: Step, asked: Asked) -> Opened:
    options, settings = request.options, request.settings
    kept_options = ("source_run", "rewrite", *(skill.model_key for skill in step.skills), *(each.name for each in step.files))
    if kept := [name for name in kept_options if getattr(options, name)]:
        raise RunCommandError(f"a resumed run keeps what it was started with, so leave out {', '.join('--' + name.replace('_', '-') for name in kept)}")
    run = Run.at(settings.folder, STAGE, asked.label, options.resume.removeprefix(f"{STAGE}/").removeprefix(f"{asked.label}/"))
    if not (run.result / RUN).is_file() or not run.work.is_dir():
        raise RunCommandError(f"no run named {options.resume} is in {run.result.parent}")
    described = read_json(run.result / RUN)
    held = read_json(run.part(step.name).result / PLAN_FILE)
    announce(run, "Going on with", request.environment)
    described[step.name] = located_paths(described[step.name], step.path_names, run.folder)
    return Opened(run, described, day_of(located(described["from"], run.folder), described["date"]), held["tiers"], held["feedback_seq"])


def run_compose(flow: Flow, step: Step, options: argparse.Namespace, environment: Environment) -> int:
    try:
        asked = asked_day(options.date)
    except TargetError as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_USAGE
    settings = read_settings(options.config, environment, flow)
    request = Request(flow, [step], options, asked, settings, environment)
    executable = find_agentrun(environment.variables)
    opened = resumed(request, step, asked) if options.resume else started(request, step, asked)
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
                skill.name: Agent(executable, chosen[skill.model_key], None, timeout, python, copied_skill(STAGE), subagents=False) for skill in step.skills
            }
            report, judged.signal = judge_step(step, part, environment, agents, options.concurrency or settings.concurrency)
        judged.reports[step.name] = report
        if (part.result / GLOSSARY_FILE).is_file():
            write_whole(Path(chosen[GLOSSARY]), (part.result / GLOSSARY_FILE).read_text(encoding="utf-8"))
        if report["complete"]:
            report["statistics"]["edition"] = put_together(day, part, run, assembling, now(environment))
            write_whole(part.result / SUMMARY, json_text(report))
        return sum_up(flow, judged, [step], environment, None)
