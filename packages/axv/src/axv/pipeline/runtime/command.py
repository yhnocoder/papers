import argparse
import hashlib
import signal
import tempfile
import textwrap
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.output import write_result
from axv.common.progress import task_board
from axv.papers.target import STDIN, TargetError
from axv.pipeline.runtime.agents.chunks import CHUNKS, chunk_folders, kept_skill, prepared
from axv.pipeline.runtime.agents.history import USAGE_FIELDS, read_invocations, write_invocations
from axv.pipeline.runtime.agents.judge import INTERRUPTED, LIMIT, SESSIONS, Agent, Judge, find_agentrun, guideline_problems, install_python, passed_chunks
from axv.pipeline.runtime.agents.lock import locked
from axv.pipeline.runtime.agents.skills import copied_skill, keep_skill
from axv.pipeline.runtime.asked import Asked, asked_of
from axv.pipeline.runtime.config import Settings, read_settings
from axv.pipeline.runtime.expectations import Expectations, Outcome, comparison, read_expectations
from axv.pipeline.runtime.phrases import counted, listed
from axv.pipeline.runtime.runs import (
    RESULTS,
    RUN,
    Run,
    json_text,
    jsonl_text,
    located,
    new_run,
    read_json,
    read_jsonl,
    recorded,
    removed_unless_whole,
    write_whole,
)
from axv.pipeline.runtime.status.state import StatusError, named_run
from axv.pipeline.runtime.status.view import readable
from axv.pipeline.runtime.step import Flow, Given, Step, Taken
from axv.pipeline.runtime.summary import (
    CANNOT_RUN,
    FINISHED,
    JUDGMENTS,
    NOT_STARTED,
    SUMMARY,
    UNFINISHED,
    attempts_part,
    cannot_run_part,
    judgments_of,
    outcome,
    unfinished_text,
)
from axv.skills.checking import PAPERS

EXIT_USAGE = 2
RESULTS_WIDTH = 78
EXIT_UNFINISHED = 3
EXIT_LIMITED = 4
EXIT_CANNOT_RUN = 5
EXIT_SIGNALLED = 128
EXIT_CODES = {UNFINISHED: EXIT_UNFINISHED, LIMIT: EXIT_LIMITED, CANNOT_RUN: EXIT_CANNOT_RUN}
WITHDRAWN_FIELDS = ("id", "title", "comments")
ASKED_HELP = (
    "the day of a batch, written YYYY-MM-DD or YYYYMMDD; or the papers to judge, each an arXiv identifier, an arxiv.org address,"
    f" or a file that lists them, one at the start of each line; {STDIN} reads them one per line"
)
EXPECT_TEXT = """\
expectations:
  --expect FILE compares the judgments with what each paper should get. Each
  line of FILE names a paper, then what it should get; # starts a note:
{example}\
  What it should get is one of these:
{values}\
  A file named as a TARGET is read the same way, one paper at the start of
  each line, so one file can name the papers and hold their expectations.
"""
RESULTS_FOLDERS = (
    "dir in the [pipeline] section of the config (~/.cache/axv without it) holds a folder for each stage, {stages}, and each holds the runs of its"
    " stage. A run of DATE is runs/date-DATE/RUN/ there, and a run of named papers is runs/papers-HASH/RUN/, where HASH stands for the set of papers"
    " and RUN is the time it started. There, run.json holds what the run was started with and summary.json what stdout shows; the run.json of a run"
    " that goes on from another names that run under from. A path these files hold is relative to dir when it lies inside dir. Each step has a folder"
    " of its own, {steps}: judgments.jsonl holds the judgments of the chunks that passed the check, and attempts.jsonl and logs/ record each attempt"
    " of each agent.{own} work/ beside runs/ holds the folders the agents work in, under the same names. sessions/ in the folder of a step there"
    " keeps the session of each agent; the session of an attempt in attempts.jsonl names it, and to ask that agent about its judgments, go on with it:"
)
RESULTS_HELP = f"""\
where the results go:
{{folders}}
    agentrun claude-code --cwd STEP/chunks/CHUNK --session-dir STEP/sessions
      --resume SESSION --prompt "..."

exit codes:
  0    every chunk passed the check; the judgments are written
  1    axv could not start judging: a wrong config, input or run, or the main
       texts could not be obtained
  2    the command line is wrong
  {EXIT_UNFINISHED}    some chunk failed all its attempts; --resume tries it again
  {EXIT_LIMITED}    the agents reached their usage limit; --resume once it resets
  {EXIT_CANNOT_RUN}    the agents cannot run here: agentrun cannot be started, the sandbox
       cannot start, or the model is unknown
  130  interrupted by Ctrl-C (143 by SIGTERM); --resume goes on
"""


class RunCommandError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class CommandHelp:
    summary: str
    description: str
    papers: str
    expect_example: str
    expect_values: str
    model: str
    results: str = ""


@dataclass(frozen=True, slots=True)
class Request:
    flow: Flow
    steps: Sequence[Step]
    options: argparse.Namespace
    asked: Asked
    settings: Settings
    environment: Environment


@dataclass(slots=True)
class Judged:
    run: Run
    described: Mapping[str, Any]
    reports: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    signal: int | None = None


def option(step: Step, name: str) -> str:
    return f"{step.name.replace('-', '_')}_{name}"


def shared_options(stage: str, taste: str) -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    shared.add_argument("asked", nargs="+", metavar="DATE | TARGET", help=ASKED_HELP)
    shared.add_argument("--resume", metavar="RUN", help="go on with this earlier run of the same papers, made by the same command, named as when it started")
    shared.add_argument("--extra", metavar="TEXT", help="a request for this run, which the agents follow over the taste and the instructions")
    shared.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in [pipeline] of the config")
    shared.add_argument("--taste", type=Path, metavar="FILE", help=f"{taste}; otherwise taste in [{stage}] of the config")
    return shared


def add_command(parsers: Any, flow: Flow, command: str, texts: CommandHelp, shared: argparse.ArgumentParser) -> None:  # noqa: ANN401
    steps = flow.commands[command]
    expecting = bool(steps[-1].expected)
    expected_text = EXPECT_TEXT.format(example=texts.expect_example, values=texts.expect_values) + "\n" if expecting else ""
    parser = parsers.add_parser(
        command.rsplit(maxsplit=1)[-1],
        parents=[shared],
        help=texts.summary,
        description=texts.description,
        epilog=texts.papers + "\n" + expected_text + results_help(flow, texts),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    if expecting:
        parser.add_argument("--expect", type=Path, metavar="FILE", help="compare the judgments with the expectations in FILE; see expectations below")
    if one_model(steps):
        parser.add_argument("--model", metavar="NAME", help=f"the model of the agents, as agentrun takes it; otherwise {texts.model}")
    for step in steps:
        for skill in step.own_models:
            parser.add_argument(
                f"--{skill.name}-model",
                dest=option(step, skill.model_key),
                metavar="NAME",
                help=(
                    f"the model of the agents for {skill.name} papers, as agentrun takes it;"
                    f" otherwise {skill.model_key} in [{step.section}] of the config, then {skill.model}"
                ),
            )
        for each in step.files:
            parser.add_argument(
                f"--{each.name}",
                dest=option(step, each.name),
                type=Path,
                metavar="FILE",
                help=f"{each.help}; otherwise {each.name} in [{step.section}] of the config" + (f", then ~/.cache/axv/{each.cached}" if each.cached else ""),
            )
        for skill in step.skills:
            parser.add_argument(
                "--instructions" if len(steps) == 1 and len(step.skills) == 1 else f"--{skill.name}-instructions",
                dest=option(step, skill.key),
                type=Path,
                metavar="FILE",
                help=f"{skill.help}, beside the taste; otherwise {skill.key} in [{step.section}] of the config",
            )
        for size in step.sizes if len(steps) == 1 else ():
            if size.help is not None:
                parser.add_argument(
                    "--" + size.name.replace("_", "-"),
                    dest=option(step, size.name),
                    type=positive,
                    metavar="N",
                    help=f"{size.help}; otherwise {size.name} in [{step.section}] of the config, then {size.default}",
                )
    if (source := steps[0].source) is not None:
        parser.add_argument(
            "--from",
            dest="source_run",
            metavar="RUN",
            help=(
                f"the run whose {source.title} step gives the papers: {source.stage}/LABEL/RUN, LABEL/RUN or RUN alone when no other run has that name,"
                " or the folder of the run"
            ),
        )
    unasked = {option(step, name): None for step in steps for name in recorded_names(step)}
    parser.set_defaults(**unasked, source_run=None, expect=None, model=None, ids=None)
    parser.set_defaults(run=partial(run_steps, flow, steps))


def one_model(steps: Sequence[Step]) -> bool:
    return any(skill.model is None for step in steps for skill in step.skills)


def recorded_names(step: Step) -> list[str]:
    models = [skill.model_key for skill in step.own_models]
    return [*(skill.key for skill in step.skills), *models, *(each.name for each in step.files), *(size.name for size in step.sizes)]


def agent_models(step: Step, described: Mapping[str, Any]) -> dict[str, str]:
    return {skill.name: described[step.name][skill.model_key] if skill.model is not None else described["model"] for skill in step.skills}


def results_help(flow: Flow, texts: CommandHelp) -> str:
    stages = listed([f"{stage}/" for stage in flow.stages], "and")
    steps = listed([f"{name}/" for name in flow.steps], "or")
    folders = RESULTS_FOLDERS.format(stages=stages, steps=steps, own=f" {texts.results}" if texts.results else "")
    return RESULTS_HELP.format(folders=textwrap.fill(folders, RESULTS_WIDTH, initial_indent="  ", subsequent_indent="  "))


def positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a whole number of at least 1")
    return int(text)


def run_steps(flow: Flow, steps: Sequence[Step], options: argparse.Namespace, environment: Environment) -> int:
    try:
        asked = asked_of(options.asked, environment.stdin, environment.directory, options.ids)
    except TargetError as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_USAGE
    settings = read_settings(options.config, environment, flow)
    executable = find_agentrun(environment.variables)
    request = Request(flow, steps, options, asked, settings, environment)
    opened = resumed(request) if options.resume else started(request)
    with opened as (run, expected), tempfile.TemporaryDirectory(prefix="axv-pipeline-") as scratch:
        python = install_python(Path(scratch) / "bin")
        described = read_described(run, steps)
        judged = Judged(run, described)
        for number, step in enumerate(steps):
            part = run.part(step.name)
            if not prepared(part):
                prepare_after(steps[number - 1], step, run, described, Given(asked, options.config, environment))
            timeout = settings.steps[step.name].timeout
            agents = {
                skill: Agent(executable, model, described["extra"], timeout, python, copied_skill(step.stage), subagents=step.subagents)
                for skill, model in agent_models(step, described).items()
            }
            judged.reports[step.name], judged.signal = judge_step(step, part, environment, agents, options.concurrency or settings.concurrency)
            if judged.signal is not None or judged.reports[step.name]["ended"] != FINISHED:
                break
        return sum_up(flow, judged, steps, environment, expected)


def prepare_after(previous: Step, step: Step, run: Run, described: Mapping[str, Any], given: Given) -> None:
    try:
        if step.entering is None:
            raise RunCommandError(f"{step.title} cannot go on from {previous.title} within one run")
        step.prepare(run.part(step.name), step.entering(run.part(previous.name)), described[step.name], given)
    except AxvError as error:
        raise RunCommandError(f"{error}; the {previous.title} step is done, so go on later with the same command and --resume {run.name}") from None


def expectations(flow: Flow, steps: Sequence[Step], options: argparse.Namespace, environment: Environment, papers: list[str]) -> Expectations | None:
    if options.expect is None:
        return None
    return read_expectations(environment.directory / options.expect, papers, steps[-1].expected, flow.expected)


def judge_step(step: Step, part: Run, environment: Environment, agents: Mapping[str, Agent], concurrency: int) -> tuple[dict[str, Any], int | None]:
    chunks = chunk_folders(part)
    passed_before = passed_chunks(part)
    invocations = read_invocations(part.result)
    invocations.append({"started_at": now(environment).isoformat(timespec="seconds"), "finished_at": None, "ended": None})
    write_invocations(part.result, invocations)
    if passed_before:
        environment.stderr.write(f"{step.title}: passed the check before, so not judged again: {', '.join(passed_before)}\n")
    waiting = [chunk for chunk in chunks if chunk.name not in passed_before]
    label = f"{step.title}: judging {counted(len(waiting), 'chunk')} of run {part.name}"
    judge = Judge(agents, part, lambda: now(environment), len(invocations))
    with signals_to(judge.interrupt):
        with task_board(environment.stderr, label, len(waiting)) as board:
            judge.judge(waiting, concurrency, board)
        return step_summary(step, judge, invocations, environment), judge.signal


def step_summary(step: Step, judge: Judge, invocations: list[dict[str, Any]], environment: Environment) -> dict[str, Any]:
    part = judge.run
    names = [chunk.name for chunk in chunk_folders(part)]
    passed = passed_chunks(part)
    papers = read_jsonl(part.result / PAPERS)
    summary: dict[str, Any] = {
        "result": recorded(part.result, part.folder),
        "work": recorded(part.work, part.folder),
        "sessions": recorded(part.work / SESSIONS, part.folder),
    }
    summary |= {"papers": len(papers), "chunks": len(names)}
    attempts = attempts_part(names, passed, judge.history, len(invocations))
    ended = outcome(attempts["states"], judge.signal)
    invocations[-1] |= {"finished_at": now(environment).isoformat(timespec="seconds"), "ended": ended}
    write_invocations(part.result, invocations)
    summary |= {"ended": ended, "invocations": invocations, "resumed": len(invocations) - 1, **attempts}
    if cannot := cannot_run_part(judge.history, len(invocations), part.name, {skill: agent.model for skill, agent in judge.agents.items()}):
        summary["cannot_run"] = cannot
    judgments = judgments_of(part, passed)
    (part.result / JUDGMENTS).write_text(jsonl_text(judgments), encoding="utf-8")
    complete = len(passed) == len(names)
    summary |= {"complete": complete, "judgments": recorded(part.result / JUDGMENTS, part.folder)}
    summary |= step.sum_up(part, judgments, papers)
    if not complete:
        summary["unjudged_papers"] = [paper["id"] for name in names if name not in passed for paper in read_jsonl(part.work / CHUNKS / name / PAPERS)]
    summary["finished_at"] = invocations[-1]["finished_at"]
    write_whole(part.result / SUMMARY, json_text(summary))
    return summary


def sum_up(flow: Flow, judged: Judged, steps: Sequence[Step], environment: Environment, expected: Expectations | None) -> int:
    run, reports, signalled = judged.run, judged.reports, judged.signal
    described = recorded_described(judged.described, steps, run.folder)
    names = [step.name for step in steps]
    summary: dict[str, Any] = {"run": run.name, "result": recorded(run.result, run.folder), "work": recorded(run.work, run.folder)}
    summary |= {name: value for name, value in described.items() if name not in names}
    for name in names:
        summary[name] = {**described[name], **reports.get(name, {"ended": NOT_STARTED})}
    unfinished = [summary[name]["ended"] for name in names if summary[name]["ended"] != FINISHED]
    ended = INTERRUPTED if signalled is not None else next(iter(unfinished), FINISHED)
    complete = all(reports.get(name, {}).get("complete") for name in names)
    usage = {name: round(sum(report["usage"][name] for report in reports.values()), 6) for name in USAGE_FIELDS}
    summary |= {"ended": ended, "complete": complete, "usage": usage}
    if expected is not None:
        titles = {paper["id"]: paper["title"] for paper in read_jsonl(run.part(names[0]).result / PAPERS)}
        summary["expectations"] = comparison(expected, outcomes_of(run, steps), titles)
    summary["finished_at"] = now(environment).isoformat(timespec="seconds")
    write_whole(run.result / SUMMARY, json_text(summary))
    write_result(environment.stdout, summary, partial(readable, flow, run.folder))
    if ended != FINISHED:
        environment.stderr.write(unfinished_text(summary, {step.name: step.title for step in steps}, run.folder))
    if signalled is not None:
        return EXIT_SIGNALLED + signalled
    return EXIT_CODES.get(ended, 0)


def outcomes_of(run: Run, steps: Sequence[Step]) -> dict[str, Outcome]:
    found: dict[str, Outcome] = {}
    for step in steps:
        found |= step.outcomes(run.part(step.name), step is steps[-1])
    return found


@contextmanager
def signals_to(handle: Callable[[int], None]) -> Generator[None]:
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous = {each: signal.signal(each, lambda number, _frame: handle(number)) for each in (signal.SIGINT, signal.SIGTERM)}
    try:
        yield
    finally:
        for each, handler in previous.items():
            signal.signal(each, handler)


def given_path(environment: Environment, path: Path | None) -> Path | None:
    return None if path is None else (environment.directory / path).resolve()


def choices_of(steps: Sequence[Step], options: argparse.Namespace, settings: Settings, environment: Environment) -> dict[str, dict[str, Any]]:
    choices: dict[str, dict[str, Any]] = {}
    for step in steps:
        configured = settings.steps[step.name]
        instructions = {key: given_path(environment, getattr(options, option(step, key))) or path for key, path in configured.instructions.items()}
        models = {skill.model_key: getattr(options, option(step, skill.model_key)) or configured.models[skill.name] for skill in step.own_models}
        files = {each.name: given_path(environment, getattr(options, option(step, each.name))) or configured.files[each.name] for each in step.files}
        if unnamed := [name for name, path in files.items() if path is None]:
            names = listed([f"--{name} or {name} in [{step.section}] of the config" for name in unnamed], "and")
            raise RunCommandError(f"{step.title} needs {listed(unnamed, 'and')}; name it with {names}")
        sizes = {name: getattr(options, option(step, name)) or default for name, default in configured.sizes.items()}
        choices[step.name] = {**{key: str(path) for key, path in {**instructions, **files}.items() if path is not None}, **models, **sizes}
    return choices


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def started(request: Request) -> Generator[tuple[Run, Expectations | None]]:
    steps, options, asked, settings, environment = request.steps, request.options, request.asked, request.settings, request.environment
    first = steps[0]
    taste = given_path(environment, options.taste) or settings.steps[first.name].taste
    choices = choices_of(steps, options, settings, environment)
    chosen_files = [Path(choices[step.name][name]) for step in steps for name in (*(skill.key for skill in step.skills), *(each.name for each in step.files))]
    if missing := [str(path) for path in (taste, *chosen_files) if not path.is_file()]:
        raise RunCommandError(f"no such file: {', '.join(missing)}")
    for step in steps:
        choices[step.name] |= {f"{each.name}_sha256": sha256_of(Path(choices[step.name][each.name])) for each in step.files}
    origin = source_origin(request, first)
    given = Given(asked, options.config, environment, origin)
    taken: Taken = first.take(given)
    papers, withdrawn = taken.papers, taken.withdrawn
    expected = expectations(request.flow, steps, options, environment, [paper["id"] for paper in papers])
    if withdrawn:
        environment.stderr.write(f"Left out {counted(len(withdrawn), 'withdrawn paper')}: {', '.join(paper['id'] for paper in withdrawn)}\n")
    began = now(environment)
    run = new_run(settings.folder, first.stage, asked.label, began)
    announce(run, "Started", environment)
    with removed_unless_whole(run):
        run.work.mkdir(parents=True)
    with locked(run, began):
        with removed_unless_whole(run):
            keep_skills(run, steps, choices, taste)
            described: dict[str, Any] = {
                **asked.source,
                "steps": [step.name for step in steps],
                **({"model": options.model or settings.steps[first.name].model} if one_model(steps) else {}),
                "extra": options.extra,
                "taste": str(taste),
                "taste_sha256": sha256_of(taste),
                "started_at": began.isoformat(timespec="seconds"),
                "papers": len(papers),
                **choices,
            }
            if withdrawn is not None:
                described["withdrawn"] = [{name: paper.get(name) for name in WITHDRAWN_FIELDS} for paper in withdrawn]
            if first.source is not None:
                described["from"] = None if origin is None else str(origin)
            write_described(run, described, steps)
            first.prepare(run.part(first.name), papers, choices[first.name], given)
        yield run, expected


def keep_skills(run: Run, steps: Sequence[Step], choices: dict[str, dict[str, Any]], taste: Path) -> None:
    for step in steps:
        for skill in step.skills:
            kept = kept_skill(run.part(step.name), skill.name)
            instructions = Path(choices[step.name][skill.key])
            keep_skill(step.stage, skill.name, kept, taste, instructions)
            if problems := guideline_problems(kept, taste, instructions):
                raise RunCommandError("; ".join(problems))
            choices[step.name][f"{skill.key}_sha256"] = sha256_of(instructions)


def finished(run: Path, step: Step) -> bool:
    summary = run / step.name / SUMMARY
    return summary.is_file() and read_json(summary).get("complete") is True


def source_origin(request: Request, step: Step) -> Path | None:
    asked, options, settings, environment = request.asked, request.options, request.settings, request.environment
    source = step.source
    if source is None:
        return None
    named = source_run(source, options, settings, environment)
    if named is not None and not finished(named, source):
        raise RunCommandError(f"{named} is not a run whose {source.title} step judged every paper")
    if named is not None or (asked.day is None and not step.named_papers_need_source):
        return named
    return latest_finished(request.flow, source, asked, settings)


def latest_finished(flow: Flow, step: Step, asked: Asked, settings: Settings) -> Path:
    runs = settings.folder / step.stage / RESULTS / asked.label
    found = next((run for run in sorted(runs.iterdir(), reverse=True) if finished(run, step)), None) if runs.is_dir() else None
    if found is None:
        asked_text = asked.day.isoformat() if asked.day is not None else " ".join(asked.ids)
        article = "an" if step.title[0] in "AEIOU" else "a"
        raise RunCommandError(f"no run in {runs} has {article} {step.title} step that judged every paper; make one with {flow.maker_of(step)} {asked_text}")
    return found


def source_run(source: Step, options: argparse.Namespace, settings: Settings, environment: Environment) -> Path | None:
    if options.source_run is None:
        return None
    folder = (environment.directory / options.source_run).resolve()
    if folder.is_dir():
        return folder
    try:
        return named_run(settings.folder, (source.stage,), options.source_run).run.result
    except StatusError as error:
        raise RunCommandError(f"{error}; no folder of that name exists either") from None


RUN_PATHS = ("from", "taste")


def recorded_described(described: Mapping[str, Any], steps: Sequence[Step], folder: Path) -> dict[str, Any]:
    return described_with(described, steps, lambda value: recorded(Path(value), folder))


def located_described(described: Mapping[str, Any], steps: Sequence[Step], folder: Path) -> dict[str, Any]:
    return described_with(described, steps, lambda value: str(located(value, folder)))


def described_with(described: Mapping[str, Any], steps: Sequence[Step], change: Callable[[Any], str]) -> dict[str, Any]:
    paths = {name: change(described[name]) for name in RUN_PATHS if described.get(name) is not None}
    parts = {
        step.name: {**described[step.name], **{key: change(described[step.name][key]) for key in step.path_names if described[step.name].get(key) is not None}}
        for step in steps
        if step.name in described
    }
    return {**described, **paths, **parts}


def write_described(run: Run, described: Mapping[str, Any], steps: Sequence[Step]) -> None:
    (run.result / RUN).write_text(json_text(recorded_described(described, steps, run.folder)), encoding="utf-8")


def read_described(run: Run, steps: Sequence[Step]) -> dict[str, Any]:
    return located_described(read_json(run.result / RUN), steps, run.folder)


def place(value: str | None) -> Path | None:
    return None if value is None else Path(value).resolve()


def announce(run: Run, doing: str, environment: Environment) -> None:
    environment.stderr.write(f"{doing} run {run.full_name}; axv status {run.full_name} shows how it goes\n")
    environment.stderr.flush()


@contextmanager
def resumed(request: Request) -> Generator[tuple[Run, Expectations | None]]:
    steps, options, environment = request.steps, request.options, request.environment
    run = resumed_run(request)
    expected = expectations(request.flow, steps, options, environment, [paper["id"] for paper in read_jsonl(run.part(steps[0].name).result / PAPERS)])
    announce(run, "Going on with", environment)
    with locked(run, now(environment)):
        yield run, expected


def resumed_run(request: Request) -> Run:
    steps, options, asked, settings, environment = request.steps, request.options, request.asked, request.settings, request.environment
    stage = steps[0].stage
    run = Run.at(settings.folder, stage, asked.label, options.resume.removeprefix(f"{stage}/").removeprefix(f"{asked.label}/"))
    if not (run.result / RUN).is_file() or not run.work.is_dir():
        raise RunCommandError(f"no run named {options.resume} is in {run.result.parent}")
    described = read_described(run, steps)
    if described["steps"] != [step.name for step in steps]:
        made_by = request.flow.command_of(described["steps"]) or f"an earlier axv, with the steps {', '.join(described['steps'])}"
        raise RunCommandError(f"{run.name} was made by {made_by}; go on with it by the same command")
    if source_text(described) != source_text(asked.source):
        raise RunCommandError(f"{run.name} judged {source_text(described)}, not {source_text(asked.source)}")
    kept: dict[str, tuple[Any, Any]] = {
        "model": (options.model, described.get("model")),
        "extra": (options.extra, described["extra"]),
        "taste": (given_path(environment, options.taste), place(described["taste"])),
    }
    if described.get("from") is not None:
        origin = source_run(steps[0].source, options, settings, environment) if steps[0].source is not None else None
        kept["from"] = (origin and origin.resolve(), place(described["from"]))
    for step in steps:
        held = described[step.name]
        given = {key: (given_path(environment, getattr(options, option(step, key))), place(held[key])) for key in step.path_names}
        given |= {
            name: (getattr(options, option(step, name)), held[name])
            for name in (*(each.model_key for each in step.own_models), *(size.name for size in step.sizes))
        }
        kept |= {option(step, name): pair for name, pair in given.items()}
    for name, (given_value, kept_value) in kept.items():
        if given_value is not None and given_value != kept_value:
            raise RunCommandError(f"{run.name} was started with {name.replace('_', ' ')} {kept_value}; a resumed run keeps it, so leave the option out")
    return run


def source_text(source: Mapping[str, Any]) -> str:
    if "date" in source and "ids" in source:
        return f"papers {', '.join(sorted(source['ids']))} of the batch of {source['date']}"
    if "date" in source:
        return f"the batch of {source['date']}"
    return f"papers {', '.join(sorted(source['ids']))}"


def now(environment: Environment) -> datetime:
    return environment.now().astimezone(UTC)
