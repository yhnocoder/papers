import argparse
import hashlib
import signal
import tempfile
import textwrap
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.common.errors import AxvError, UsageError
from axv.common.exits import EXIT_CODES_HELP, FAILED, LIMITED, PAPERS_FAILED
from axv.common.help import DescribedHelpFormatter, filled
from axv.common.output import write_result
from axv.common.progress import task_board
from axv.papers.target import STDIN
from axv.pipeline.runtime.agents.chunks import CHUNKS, chunk_folders, kept_skill, prepared
from axv.pipeline.runtime.agents.history import USAGE_FIELDS, read_invocations, write_invocations
from axv.pipeline.runtime.agents.judge import INTERRUPTED, LIMIT, SESSIONS, Agent, Judge, find_agentrun, guideline_problems, install_python, passed_chunks
from axv.pipeline.runtime.agents.lock import locked
from axv.pipeline.runtime.agents.skills import INSTRUCTIONS, TASTE, copied_skill, keep_skill
from axv.pipeline.runtime.asked import Asked, asked_of
from axv.pipeline.runtime.config import Settings, read_settings
from axv.pipeline.runtime.expectations import Expectations, Outcome, comparison, read_expectations
from axv.pipeline.runtime.phrases import counted, listed
from axv.pipeline.runtime.publishing import PUBLISH_HELP, publishable, published_at_end, pulled_into_cache
from axv.pipeline.runtime.results import BASE, CODE, FROM, INPUTS, Results, carried_over
from axv.pipeline.runtime.runs import (
    RUN,
    Run,
    json_text,
    jsonl_text,
    located,
    new_run,
    read_json,
    read_jsonl,
    recorded,
    reference,
    removed_unless_whole,
    write_whole,
)
from axv.pipeline.runtime.status.state import StatusError, named_run
from axv.pipeline.runtime.status.view import readable
from axv.pipeline.runtime.step import DataFile, Flow, Given, Papers, Step, Taken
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

RESULTS_WIDTH = 78
EXIT_CODES = {UNFINISHED: PAPERS_FAILED, LIMIT: LIMITED, CANNOT_RUN: FAILED, INTERRUPTED: FAILED}
WITHDRAWN_FIELDS = ("id", "title", "comments")
SCOPE = "DATE [ID ...] | ID ... | FILE"
SCOPE_HELP = (
    "DATE, the day arXiv lists the batch under, written YYYY-MM-DD, for its whole batch; DATE and the ids of some of its papers;"
    f" or ids alone, or a file that lists them one at the start of each line, for papers outside any day ({STDIN} reads them from stdin)"
)
CONFIG_HELP = f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
RESUME_HELP = (
    "go on with this run that did not finish: {stage}/LABEL/RUN as printed when it started, LABEL/RUN, RUN alone when no other run of {stage}"
    " has that name, or its folder. The run keeps what it was started with, so the papers need not be named again"
)
DRY_RUN_HELP = "list the papers, the input prepared for each and what would run, without starting any agent or making a run"
SCOPE_TEXT = """\
what it works on:
  DATE is the day arXiv lists the batch under, written YYYY-MM-DD: the
  morning it comes out in Beijing. There is a batch on weekdays only.
{forms}
  The current result of a stage for a day is its latest complete run of that
  day on this machine; with --publish, the one in the bucket instead, which
  the run then starts from. {kept}
"""
EXPECT_TEXT = """\
expectations:
  --expect FILE compares the judgments with what each paper should get. Each
  line of FILE names a paper, then what it should get; # starts a note:
{example}\
  What it should get is one of these:
{values}\
  A file named as the papers is read the same way, one paper at the start of
  each line, so one file can name the papers and hold their expectations.
"""
RESULTS_FOLDERS = (
    "dir in the [pipeline] section of the config (~/.cache/axv without it) holds a folder for each stage, {stages}, and each holds the runs of its"
    " stage. A run of DATE is runs/date-DATE/RUN/ there, and a run of papers outside any day is runs/papers-HASH/RUN/, where HASH stands for the"
    " set of papers and RUN is the time it started. There, run.json holds what the run was started with and the result it completes (base), and"
    " summary.json what stdout shows. A path these files hold is relative to dir when it lies inside dir. Each step has a folder of its own, {steps}:"
    " {inputs} holds the input of each paper, judgments.jsonl the judgments of the chunks that passed the check, and attempts.jsonl and logs/ record"
    " each attempt of each agent.{own} work/ beside runs/ holds the folders the agents work in, under the same names. sessions/ in the folder of a step"
    " there keeps the session of each agent; the session of an attempt in attempts.jsonl names it, and to ask that agent about its judgments, go on"
    " with it:"
)
RESULTS_HELP = """\
where the results go:
{folders}
    agentrun claude-code --cwd STEP/chunks/CHUNK --session-dir STEP/sessions
      --resume SESSION --prompt "..."

"""


class RunCommandError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class CommandHelp:
    summary: str
    description: str
    forms: str
    expect_example: str = ""
    expect_values: str = ""
    model: str = ""
    results: str = ""


@dataclass(frozen=True, slots=True)
class Request:
    flow: Flow
    steps: Sequence[Step]
    options: argparse.Namespace
    asked: Asked
    settings: Settings
    environment: Environment
    results: Results
    resumed: Run | None = None


@dataclass(slots=True)
class Judged:
    run: Run
    described: Mapping[str, Any]
    reports: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    signal: int | None = None


def option(step: Step, name: str) -> str:
    return f"{step.name.replace('-', '_')}_{name}"


INPUTS_KEPT = f"""Each run keeps in {INPUTS} what it read for
  each paper: versions and checksums, and the results it came from.
"""


def scope_text(forms: str, kept: str = INPUTS_KEPT) -> str:
    return SCOPE_TEXT.format(forms=forms, kept=kept)


@dataclass(frozen=True, slots=True)
class Scope:
    metavar: str
    help: str


EVERY_SCOPE = Scope(SCOPE, SCOPE_HELP)


def common_options(parser: argparse.ArgumentParser, stage: str, *, agents: bool, publish: str = "", scope: Scope = EVERY_SCOPE) -> None:
    parser.add_argument("scope", nargs="*", metavar=scope.metavar, help=scope.help)
    parser.add_argument("--resume", metavar="RUN", help=RESUME_HELP.format(stage=stage))
    parser.add_argument("--publish", action="store_true", help=PUBLISH_HELP + publish)
    parser.add_argument("--dry-run", action="store_true", help=DRY_RUN_HELP)
    parser.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in [pipeline] of the config")
    if agents:
        parser.add_argument("--extra", metavar="TEXT", help="a request for this run, which the agents follow over the taste and the instructions")
    parser.add_argument("--config", type=Path, metavar="PATH", help=CONFIG_HELP)


def add_command(parsers: Any, flow: Flow, command: str, texts: CommandHelp, taste: str | None) -> argparse.ArgumentParser:  # noqa: ANN401
    steps = flow.commands[command]
    expected = [step for step in steps if step.expected]
    parser = parsers.add_parser(
        command,
        help=texts.summary,
        description=filled(texts.description),
        epilog=scope_text(texts.forms) + "\n" + expectations_help(texts, expected) + results_help(flow, texts) + EXIT_CODES_HELP,
        formatter_class=DescribedHelpFormatter,
    )
    common_options(parser, command, agents=True)
    if len(steps) > 1:
        parser.add_argument(
            "--step", choices=[step.name for step in steps], help="run only this step; otherwise " + listed([step.name for step in steps], "then")
        )
    if taste is not None:
        parser.add_argument("--taste", type=Path, metavar="FILE", help=f"{taste}; otherwise taste in [{command}] of the config")
    if expected:
        parser.add_argument("--expect", type=Path, metavar="FILE", help="compare the judgments with the expectations in FILE; see expectations below")
    if one_model(steps):
        parser.add_argument("--model", metavar="NAME", help=f"the model of the agents, as agentrun takes it; otherwise {texts.model}")
    for step in steps:
        add_step_options(parser, step, steps)
    unasked = {option(step, name): None for step in steps for name in recorded_names(step)}
    parser.set_defaults(**unasked, expect=None, model=None, step=None, tier=None, taste=None)
    parser.set_defaults(run=partial(run_steps, flow, command))
    return parser


def add_step_options(parser: argparse.ArgumentParser, step: Step, steps: Sequence[Step]) -> None:
    prefix = "" if len(steps) == 1 else f"{step.name}-"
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
            f"--{prefix}instructions" if len(step.skills) == 1 else f"--{skill.name}-instructions",
            dest=option(step, skill.key),
            type=Path,
            metavar="FILE",
            help=f"{skill.help}, beside the taste; otherwise {skill.key} in [{step.section}] of the config",
        )
    for size in step.sizes:
        if size.help is not None:
            default = size.default if size.default is not None else "no limit"
            parser.add_argument(
                f"--{prefix}" + size.name.replace("_", "-"),
                dest=option(step, size.name),
                type=positive,
                metavar="N",
                help=f"{size.help}; otherwise {size.name} in [{step.section}] of the config, then {default}",
            )


def expectations_help(texts: CommandHelp, expected: Sequence[Step]) -> str:
    return EXPECT_TEXT.format(example=texts.expect_example, values=texts.expect_values) + "\n" if expected else ""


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
    folders = RESULTS_FOLDERS.format(stages=stages, steps=steps, inputs=INPUTS, own=f" {texts.results}" if texts.results else "")
    return RESULTS_HELP.format(folders=textwrap.fill(folders, RESULTS_WIDTH, initial_indent="  ", subsequent_indent="  ", break_on_hyphens=False))


def positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a whole number of at least 1")
    return int(text)


def chosen_steps(flow: Flow, command: str, options: argparse.Namespace) -> list[Step]:
    steps = list(flow.commands[command])
    chosen = getattr(options, "step", None)
    return [step for step in steps if step.name == chosen] if chosen else steps


def request_of(flow: Flow, steps: Sequence[Step], options: argparse.Namespace, environment: Environment) -> Request:
    settings = read_settings(options.config, environment, flow)
    results = Results(flow.steps, settings.folder, settings.remote, environment.stderr, from_bucket=options.publish)
    stage = steps[0].stage
    resumed = resumed_run(settings, stage, options.resume, environment) if options.resume else None
    named = asked_of(options.scope, environment.stdin, environment.directory) if options.scope else None
    if resumed is not None:
        asked = Asked.of(read_json(resumed.result / RUN))
        if named is not None and (named.day, sorted(named.ids)) != (asked.day, sorted(asked.ids)):
            raise UsageError(f"{resumed.full_name} works on {asked.described()}, not {named.described()}; leave them out to go on with it")
    elif named is not None:
        asked = named
    else:
        raise UsageError(f"name DATE, DATE and the ids of some of its papers, or papers outside any day; or --resume a run of {stage}")
    if options.publish and asked.day is None:
        raise UsageError("--publish publishes the result of a day, and papers outside any day are kept on this machine only")
    if options.publish:
        publishable(settings, environment)
    return Request(flow, steps, options, asked, settings, environment, results, resumed)


def resumed_run(settings: Settings, stage: str, name: str, environment: Environment) -> Run:
    parts = name.strip("/").split("/")
    if len(parts) == 3 and parts[0] != stage and (settings.folder / parts[0]).is_dir() and not (environment.directory / name).is_dir():  # noqa: PLR2004
        raise UsageError(f"{name} is a run of {parts[0]}; go on with it by axv {parts[0]} --resume {name}")
    try:
        return named_run(settings.folder, (stage,), name, environment.directory).run
    except StatusError as error:
        raise RunCommandError(str(error)) from None


def upstream_of(request: Request) -> Callable[[Step], Path]:
    asked, results = request.asked, request.results

    def upstream(step: Step) -> Path:
        if asked.day is None:
            raise RunCommandError(f"papers outside any day have no result of {step.title} to read")
        date = asked.day.isoformat()
        found = results.current(step, date)
        if found is not None:
            return found
        maker = request.flow.maker_of(step)
        if results.from_bucket:
            remote = request.settings.remote
            bucket = remote.buckets.pool if remote is not None else "the bucket"
            raise RunCommandError(
                f"{bucket} holds no result of {step.title} of {date} to start from; publish one first, with {maker} {date} --publish or axv publish {date}"
            )
        raise RunCommandError(
            f"this machine holds no complete result of {step.title} of {date}; make one with {maker} {date},"
            " or add --publish to start from the one in the bucket"
        )

    return upstream


def current_of(request: Request) -> Callable[[Step], Path | None]:
    def current(step: Step) -> Path | None:
        return None if request.asked.day is None else request.results.current(step, request.asked.day.isoformat())

    return current


def given_of(request: Request) -> Given:
    return Given(request.asked, request.options.config, request.environment, upstream_of(request), current_of(request), getattr(request.options, "tier", None))


def run_steps(flow: Flow, command: str, options: argparse.Namespace, environment: Environment) -> int:
    request = request_of(flow, chosen_steps(flow, command, options), options, environment)
    if options.dry_run:
        if request.resumed is None:
            choices_of(request)
        return dry_run(request)
    steps, settings = request.steps, request.settings
    executable = find_agentrun(environment.variables)
    opened = resumed(request) if request.resumed is not None else started(request)
    with opened as (run, expected), tempfile.TemporaryDirectory(prefix="axv-pipeline-") as scratch:
        steps = [flow.step_named(name) for name in read_json(run.result / RUN)["steps"]]
        python = install_python(Path(scratch) / "bin")
        described = read_described(run, steps)
        judged = Judged(run, described)
        for number, step in enumerate(steps):
            part = run.part(step.name)
            if not prepared(part):
                prepare_after(request, steps[number - 1], step, run, described)
            timeout = settings.steps[step.name].timeout
            agents = {
                skill: Agent(executable, model, described["extra"], timeout, python, copied_skill(step.stage), subagents=step.subagents)
                for skill, model in agent_models(step, described).items()
            }
            judged.reports[step.name], judged.signal = judge_step(step, part, environment, agents, options.concurrency or settings.concurrency)
            if judged.reports[step.name]["complete"]:
                carried_over(run, step)
            if judged.signal is not None or judged.reports[step.name]["ended"] != FINISHED:
                break
        code = sum_up(flow, judged, steps, environment, expected)
        if options.publish:
            published_at_end(request, run, steps)
        return code


def prepare_after(request: Request, previous: Step, step: Step, run: Run, described: Mapping[str, Any]) -> None:
    try:
        if step.entering is None:
            raise RunCommandError(f"{step.title} cannot go on from {previous.title} within one run")
        papers = step.entering(run.part(previous.name))
        if request.asked.ids:
            papers = [paper for paper in papers if paper["id"] in request.asked.ids]
        taken_from = {previous.name: run.result}
        given = replace(given_of(request), taken_from=taken_from)
        step.prepare(run.part(step.name), papers, described[step.name], given)
        write_inputs(request, step, run.part(step.name), papers, taken_from)
    except AxvError as error:
        raise RunCommandError(f"{error}; the {previous.title} step is done, so go on later with --resume {run.full_name}") from None


def write_inputs(request: Request, step: Step, part: Run, papers: Papers, taken_from: Mapping[str, Path]) -> None:
    sources = {name: request.results.reference(result, request.flow.steps[name]) for name, result in taken_from.items()}
    digests = step.digests(part) if step.digests is not None else {}
    rows = [step.inputs(paper) | digests.get(paper["id"], {}) | ({FROM: sources} if sources else {}) for paper in papers]
    (part.result / INPUTS).write_text(jsonl_text(rows), encoding="utf-8")


def expectations(steps: Sequence[Step], flow: Flow, options: argparse.Namespace, environment: Environment, papers: list[str]) -> Expectations | None:
    expect: Path | None = getattr(options, "expect", None)
    if expect is None:
        return None
    return read_expectations(environment.directory / expect, papers, steps[-1].expected, flow.expected)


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
    if cannot := cannot_run_part(judge.history, len(invocations), Run.of(part.result.parent).full_name, models_of(judge.agents)):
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


def models_of(agents: Mapping[str, Agent]) -> dict[str, str]:
    return {skill: agent.model for skill, agent in agents.items()}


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
        environment.stderr.write(unfinished_text(summary, {step.name: step.title for step in steps}, run.folder, run.full_name))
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


def cached_file(request: Request, path: Path | None, each: DataFile) -> None:
    environment = request.environment
    if path is None or each.cached is None or path != environment.cache / each.cached:
        return
    if request.options.publish:
        pulled_into_cache(request.settings.remote, path, environment)
    if path.is_file():
        return
    if request.options.publish:
        raise RunCommandError(f"neither this machine nor the bucket holds the {each.name}; name one with --{each.name}")
    raise RunCommandError(f"this machine holds no {each.name} at {path}; it comes from the bucket when the run has --publish, or name one with --{each.name}")


def choices_of(request: Request) -> dict[str, dict[str, Any]]:
    steps, options, settings, environment = request.steps, request.options, request.settings, request.environment
    choices: dict[str, dict[str, Any]] = {}
    for step in steps:
        configured = settings.steps[step.name]
        instructions = {key: given_path(environment, getattr(options, option(step, key))) or path for key, path in configured.instructions.items()}
        models = {skill.model_key: getattr(options, option(step, skill.model_key)) or configured.models[skill.name] for skill in step.own_models}
        files = {each.name: given_path(environment, getattr(options, option(step, each.name))) or configured.files[each.name] for each in step.files}
        for each in step.files:
            cached_file(request, files[each.name], each)
        if unnamed := [name for name, path in files.items() if path is None]:
            names = listed([f"--{name} or {name} in [{step.section}] of the config" for name in unnamed], "and")
            raise RunCommandError(f"{step.title} needs {listed(unnamed, 'and')}; name it with {names}")
        sizes = {name: getattr(options, option(step, name)) or default for name, default in configured.sizes.items()}
        choices[step.name] = {**{key: str(path) for key, path in {**instructions, **files}.items() if path is not None}, **models, **sizes}
    return choices


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def taken_papers(request: Request, step: Step) -> Taken:
    taken = step.take(given_of(request))
    if request.asked.ids and request.asked.day is not None:
        base = request.results.current(step, request.asked.day.isoformat())
        if base is None:
            request.environment.stderr.write(
                f"No complete result of {step.title} of {request.asked.day.isoformat()} to complete, so this run holds only the papers named"
                " and does not count as the result of the day\n"
            )
    return taken


def withdrawn_note(taken: Taken, environment: Environment) -> None:
    if taken.withdrawn:
        environment.stderr.write(f"Left out {counted(len(taken.withdrawn), 'withdrawn paper')}: {', '.join(paper['id'] for paper in taken.withdrawn)}\n")


@contextmanager
def started(request: Request, kept: Mapping[str, Mapping[str, Any]] | None = None) -> Generator[tuple[Run, Expectations | None]]:
    steps, options, asked, settings, environment = request.steps, request.options, request.asked, request.settings, request.environment
    first = steps[0]
    skilled = any(step.skills for step in steps)
    taste = given_path(environment, getattr(options, "taste", None)) or settings.steps[first.name].taste
    choices = choices_of(request)
    for name, held in (kept or {}).items():
        choices[name] |= held
    chosen_files = [Path(choices[step.name][name]) for step in steps for name in (*(skill.key for skill in step.skills), *(each.name for each in step.files))]
    if missing := [str(path) for path in ((taste,) if skilled else ()) + tuple(chosen_files) if not path.is_file()]:
        raise RunCommandError(f"no such file: {', '.join(missing)}")
    for step in steps:
        choices[step.name] |= {f"{each.name}_sha256": sha256_of(Path(choices[step.name][each.name])) for each in step.files}
    taken = taken_papers(request, first)
    papers = taken.papers
    expected = expectations(steps, request.flow, options, environment, [paper["id"] for paper in papers])
    withdrawn_note(taken, environment)
    bases = {step.name: based_on(request, step) for step in steps}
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
                **({"model": getattr(options, "model", None) or settings.steps[first.name].model} if one_model(steps) else {}),
                **({"tier": request.options.tier} if getattr(request.options, "tier", None) else {}),
                "extra": getattr(options, "extra", None),
                "started_at": began.isoformat(timespec="seconds"),
                CODE: environment.code(),
                "papers": len(papers),
                **{step.name: kept_choices(step, choices[step.name]) | bases[step.name] for step in steps},
            }
            if taken.withdrawn is not None:
                described["withdrawn"] = [{name: paper.get(name) for name in WITHDRAWN_FIELDS} for paper in taken.withdrawn]
            write_described(run, described, steps)
            given = replace(given_of(request), taken_from=taken.taken_from)
            first.prepare(run.part(first.name), papers, choices[first.name], given)
            write_inputs(request, first, run.part(first.name), papers, taken.taken_from)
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


def kept_choices(step: Step, chosen: Mapping[str, Any]) -> dict[str, Any]:
    skills = {name for skill in step.skills for name in (skill.key, f"{skill.key}_sha256")}
    return {name: value for name, value in chosen.items() if name not in skills}


def based_on(request: Request, step: Step) -> dict[str, Any]:
    asked = request.asked
    if asked.day is None:
        return {}
    base = request.results.current(step, asked.day.isoformat())
    return {BASE: None if base is None else reference(base, request.settings.folder)}


def recorded_described(described: Mapping[str, Any], steps: Sequence[Step], folder: Path) -> dict[str, Any]:
    return described_with(described, steps, lambda path: recorded(Path(path), folder))


def located_described(described: Mapping[str, Any], steps: Sequence[Step], folder: Path) -> dict[str, Any]:
    return described_with(described, steps, lambda path: str(located(path, folder)))


def described_with(described: Mapping[str, Any], steps: Sequence[Step], path_of: Callable[[str], str]) -> dict[str, Any]:
    parts = {
        step.name: {**described[step.name], **{key: path_of(described[step.name][key]) for key in step.path_names if described[step.name].get(key) is not None}}
        for step in steps
        if step.name in described
    }
    return {**described, **parts}


def write_described(run: Run, described: Mapping[str, Any], steps: Sequence[Step]) -> None:
    (run.result / RUN).write_text(json_text(recorded_described(described, steps, run.folder)), encoding="utf-8")


def read_described(run: Run, steps: Sequence[Step]) -> dict[str, Any]:
    return located_described(read_json(run.result / RUN), steps, run.folder)


def place(value: str | None) -> Path | None:
    return None if value is None else Path(value).resolve()


def changed_skill_files(request: Request, run: Run, steps: Sequence[Step]) -> str | None:
    options, environment = request.options, request.environment
    for step in steps:
        for skill in step.skills:
            kept = kept_skill(run.part(step.name), skill.name)
            given = {
                TASTE: given_path(environment, getattr(options, "taste", None)),
                INSTRUCTIONS: given_path(environment, getattr(options, option(step, skill.key), None)),
            }
            for name, path in given.items():
                if path is not None and (not path.is_file() or not (kept / name).is_file() or path.read_bytes() != (kept / name).read_bytes()):
                    return "taste" if name == TASTE else f"{skill.name} instructions"
    return None


def announce(run: Run, doing: str, environment: Environment) -> None:
    environment.stderr.write(f"{doing} run {run.full_name}; axv status {run.full_name} shows how it goes\n")
    environment.stderr.flush()


@contextmanager
def resumed(request: Request) -> Generator[tuple[Run, Expectations | None]]:
    environment = request.environment
    run = resumed_of(request)
    steps = kept_steps(request, run)
    expected = expectations(steps, request.flow, request.options, environment, [paper["id"] for paper in read_jsonl(run.part(steps[0].name).result / PAPERS)])
    announce(run, "Going on with", environment)
    with locked(run, now(environment)):
        yield run, expected


def resumed_of(request: Request) -> Run:
    if request.resumed is None:
        raise RunCommandError("no run to go on with")
    return request.resumed


def kept_steps(request: Request, run: Run) -> list[Step]:
    options, environment = request.options, request.environment
    if not run.work.is_dir():
        raise RunCommandError(f"{run.full_name} has no work folder left at {run.work}, so it cannot go on")
    described = read_described(run, request.steps)
    steps = [request.flow.step_named(name) for name in described["steps"]]
    if getattr(options, "step", None) is not None and [step.name for step in steps] != [options.step]:
        raise UsageError(f"{run.full_name} runs the steps {', '.join(described['steps'])}; leave --step out to go on with it")
    kept: dict[str, tuple[Any, Any]] = {name: (getattr(options, name, None), described.get(name)) for name in ("model", "extra", "tier")}
    if (changed := changed_skill_files(request, run, steps)) is not None:
        raise RunCommandError(f"{run.full_name} was started with another {changed}; a resumed run keeps it, so leave the option out")
    for step in steps:
        held = described[step.name]
        given = {key: (given_path(environment, getattr(options, option(step, key), None)), place(held[key])) for key in step.path_names}
        given |= {
            name: (getattr(options, option(step, name), None), held.get(name))
            for name in (*(each.model_key for each in step.own_models), *(size.name for size in step.sizes))
        }
        kept |= {option(step, name): pair for name, pair in given.items()}
    for name, (given_value, kept_value) in kept.items():
        if given_value is not None and given_value != kept_value:
            raise RunCommandError(f"{run.full_name} was started with {name.replace('_', ' ')} {kept_value}; a resumed run keeps it, so leave the option out")
    return steps


def dry_run(request: Request) -> int:
    asked, environment = request.asked, request.environment
    if request.resumed is not None:
        run = request.resumed
        steps = kept_steps(request, run)
        shown: dict[str, Any] = {"dry_run": True, "run": run.full_name, "goes_on_with": [step.name for step in steps if not finished_step(run, step)]}
        write_result(environment.stdout, shown)
        return 0
    first = request.steps[0]
    taken = taken_papers(request, first)
    withdrawn_note(taken, environment)
    sources: dict[str, Any] = {name: request.results.reference(result, request.flow.steps[name]) for name, result in taken.taken_from.items()}
    papers = [first.inputs(paper) for paper in taken.papers]
    shown = {
        "dry_run": True,
        "starts": f"{first.stage}/{asked.label}/RUN",
        "scope": asked.source,
        "steps": {step.name: step_plan(request, step, first) for step in request.steps},
        "from": sources,
        "publish": bool(request.options.publish),
        "papers": papers,
    }
    write_result(environment.stdout, shown, dry_run_view)
    return 0


def finished_step(run: Run, step: Step) -> bool:
    summary = run.part(step.name).result / SUMMARY
    return summary.is_file() and read_json(summary).get("complete") is True


def step_plan(request: Request, step: Step, first: Step) -> dict[str, Any]:
    plan: dict[str, Any] = {"title": step.title}
    plan |= based_on(request, step)
    if step is not first:
        plan["papers"] = f"those {request.steps[request.steps.index(step) - 1].title} lets in"
    return plan


def dry_run_view(shown: Mapping[str, Any]) -> RenderableType:
    lines: list[RenderableType] = [Text(f"Would start a run under {shown['starts']}, without starting any agent now", style="bold")]
    for name, plan in shown["steps"].items():
        base = plan.get(BASE)
        completes = "" if BASE not in plan else f"; completes {base}" if base else "; completes no earlier result"
        lines.append(Text(f"{plan['title']} ({name}): {plan.get('papers', counted(len(shown['papers']), 'paper'))}{completes}"))
    for name, held in shown["from"].items():
        lines.append(Text(f"Reads {name} from {held['run']}"))
    if shown["publish"]:
        lines.append(Text("Publishes the result when it is complete"))
    table = Table(box=None, padding=(0, 2, 0, 0), header_style="dim")
    columns = list(dict.fromkeys(key for paper in shown["papers"] for key in paper))
    for column in columns:
        table.add_column(column, overflow="fold")
    for paper in shown["papers"]:
        table.add_row(*(str(paper.get(column, "")) for column in columns))
    return Group(*lines, table)


def now(environment: Environment) -> datetime:
    return environment.now().astimezone(UTC)
