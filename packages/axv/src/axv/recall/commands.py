import argparse
import hashlib
import signal
import tempfile
import threading
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

from axv.catalog.config import local_directory
from axv.catalog.store import Store
from axv.config import VARIABLE
from axv.environment import Environment
from axv.errors import AxvError
from axv.output import write_result
from axv.papers.commands import STDIN
from axv.papers.target import TargetError
from axv.progress import status_line, task_board
from axv.recall import abstract, main_text, status_command
from axv.recall.asked import Asked, asked_of
from axv.recall.batch import batch_papers, named_papers
from axv.recall.config import SIZES, RecallSettings, read_settings
from axv.recall.expectations import NEXT_STEP, THROUGH_MAIN_TEXT, Expectations, Outcome, comparison, read_expectations
from axv.recall.history import USAGE_FIELDS, read_invocations, write_invocations
from axv.recall.lock import locked
from axv.recall.sessions import INTERRUPTED, LIMIT, SESSIONS, Agent, Judge, counted, find_agentrun, guideline_problems, install_python, passed_chunks
from axv.recall.skill import ABSTRACT, COMMANDS, MAIN_TEXT, TITLES, keep_skill
from axv.recall.stage import (
    CHUNKS,
    KEPT_SKILL,
    PAPERS,
    RESULTS,
    RUN,
    Batch,
    Run,
    chunk_folders,
    json_text,
    jsonl_text,
    new_run,
    read_json,
    read_jsonl,
    removed_unless_whole,
    staged,
    write_whole,
)
from axv.recall.status import StatusError, named_run
from axv.recall.summary import (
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
from axv.recall.view import readable

EXIT_USAGE = 2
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
DAY_HELP = {
    "run": """\
a day:
  DATE names the new papers submitted from 14:00 New York time on the weekday
  before to 14:00 on DATE, less those withdrawn. Abstract judges them all, and
  Main text reads the ones Abstract lets in.
""",
    ABSTRACT: """\
a day:
  DATE names the new papers submitted from 14:00 New York time on the weekday
  before to 14:00 on DATE, less those withdrawn.
""",
    MAIN_TEXT: """\
the papers it reads:
  For DATE, the papers that the Abstract step of an earlier run let in: want,
  unsure and cannot judge. That run is the one --from names, or else the
  latest run of DATE whose Abstract step judged every paper. For named papers,
  those papers; --from then lends them the questions its Abstract step left.
  Each agent reads the main text of a paper; the appendix lies beside it, for
  when the main text does not settle the judgment. A paper whose text cannot
  be obtained or converted is not judged, and the summary names it.
""",
}
IN_OUT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 in
"""
VERDICT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 keep
    2606.05315 related
"""
EXPECT_HELP = {
    "run": (
        VERDICT_EXAMPLE,
        """\
    in       it enters Ranking: Main text judges it keep or cannot judge
    out      it does not: Abstract judges it no, or Main text judges it
             related only or drop
    keep     Main text judges it keep
    related  Main text judges it related only
""",
    ),
    ABSTRACT: (
        IN_OUT_EXAMPLE,
        """\
    in       it enters Main text: want, unsure or cannot judge
    out      it does not: no
  keep and related are verdicts of Main text, so this command refuses them.
""",
    ),
    MAIN_TEXT: (
        VERDICT_EXAMPLE,
        """\
    in       it enters Ranking: keep or cannot judge
    out      it does not: related only or drop
    keep     it is judged keep
    related  it is judged related only
""",
    ),
}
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
RESULTS_HELP = f"""\
where the results go:
  dir in the [recall] section of the config (~/.cache/axv/recall without it)
  holds every run. A run of DATE is runs/date-DATE/RUN/ in it, and a run of
  named papers is runs/papers-HASH/RUN/, where HASH stands for the set of
  papers and RUN is the time it started. There, run.json holds what the run
  was started with and summary.json what stdout shows. Each step has a folder
  of its own, {ABSTRACT}/ and {MAIN_TEXT}/: judgments.jsonl holds its judgments once
  all its chunks pass the check, and attempts.jsonl and logs/ record each
  attempt of each agent. work/ beside runs/ holds the folders the agents work
  in, under the same names. sessions/ in the folder of a step there keeps the
  session of each agent; the session of an attempt in attempts.jsonl names it,
  and to ask that agent about its judgments, go on with it:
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
DESCRIPTIONS = {
    "run": (
        "judge the papers by their abstracts, then the ones let in by their main text",
        (
            "Judge the papers in two steps, one agent for each chunk: Abstract reads the title and abstract of every paper,"
            " and Main text reads the main text of each paper Abstract lets in. Then sum up the judgments."
        ),
    ),
    ABSTRACT: (
        "only the Abstract step: judge the papers by their title and abstract",
        "Judge every paper by its title and abstract, one agent for each chunk, and sum up the judgments.",
    ),
    MAIN_TEXT: (
        "only the Main text step: judge the papers by their main text",
        "Judge each paper by its main text, one agent for each chunk, and sum up the judgments.",
    ),
}


class RecallError(AxvError):
    pass


@dataclass(slots=True)
class Judged:
    run: Run
    described: Mapping[str, Any]
    reports: dict[str, dict[str, Any]] = field(default_factory=dict[str, dict[str, Any]])
    signal: int | None = None


def option(step: str, name: str) -> str:
    return f"{step.replace('-', '_')}_{name}"


def flag(name: str) -> str:
    return "--" + name.replace("_", "-")


def configure(commands: Any) -> None:  # noqa: ANN401
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    shared.add_argument("asked", nargs="+", metavar="DATE | TARGET", help=ASKED_HELP)
    shared.add_argument("--resume", metavar="RUN", help="go on with this earlier run of the same papers, made by the same command, named as in the summary")
    shared.add_argument("--expect", type=Path, metavar="FILE", help="compare the judgments with the expectations in FILE; see expectations below")
    shared.add_argument("--model", metavar="NAME", help="the model of the agents, as agentrun takes it; otherwise model in the config")
    shared.add_argument("--extra", metavar="TEXT", help="a request for this run, which the agents follow over the taste and the instructions")
    shared.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in the config")
    shared.add_argument("--taste", type=Path, metavar="FILE", help="what papers the reader wants, which every step judges by; otherwise taste in the config")
    recall = commands.add_parser("recall", help="sort papers with agents: first by their abstracts, then by their main text")
    steps = recall.add_subparsers(dest="recall_command", required=True, metavar="COMMAND")
    for name, chosen in COMMANDS.items():
        summary, description = DESCRIPTIONS[name]
        parser = steps.add_parser(
            name,
            parents=[shared],
            help=summary,
            description=description,
            epilog=DAY_HELP[name] + "\n" + EXPECT_TEXT.format(example=EXPECT_HELP[name][0], values=EXPECT_HELP[name][1]) + "\n" + RESULTS_HELP,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        for step in chosen:
            named = "--instructions" if len(chosen) == 1 else f"--{step}-instructions"
            parser.add_argument(
                named,
                dest=option(step, "instructions"),
                type=Path,
                metavar="FILE",
                help=f"how the {TITLES[step]} step judges, beside the taste; otherwise instructions in [recall.{step}] of the config",
            )
            if len(chosen) == 1:
                parser.add_argument(
                    "--chunk-size",
                    dest=option(step, "chunk_size"),
                    type=positive,
                    metavar="N",
                    help=f"the most papers one agent judges; otherwise chunk_size in [recall.{step}] of the config, then {SIZES[step]['chunk_size']}",
                )
        if name == MAIN_TEXT:
            parser.add_argument(
                "--chunk-chars",
                dest=option(MAIN_TEXT, "chunk_chars"),
                type=positive,
                metavar="N",
                help=(
                    "the most characters of main text one agent reads, though a longer paper gets a chunk of its own;"
                    f" otherwise chunk_chars in [recall.{MAIN_TEXT}] of the config, then {SIZES[MAIN_TEXT]['chunk_chars']}"
                ),
            )
            parser.add_argument(
                "--from",
                dest="source_run",
                metavar="RUN",
                help="the run whose Abstract step lets the papers in: LABEL/RUN, RUN alone when no other run has that name, or the folder of the run",
            )
        unasked = {option(step, name): None for step in COMMANDS["run"] for name in ("instructions", *SIZES[step])}
        parser.set_defaults(**unasked, source_run=None)
        parser.set_defaults(run=partial(run_recall, chosen))
    status_command.configure(steps)


def positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a whole number of at least 1")
    return int(text)


def run_recall(steps: Sequence[str], options: argparse.Namespace, environment: Environment) -> int:
    try:
        asked = asked_of(options.asked, environment.stdin, environment.directory)
    except TargetError as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_USAGE
    settings = read_settings(options.config, environment)
    executable = find_agentrun(environment.variables)
    opened = resumed(steps, options, asked, settings, environment) if options.resume else started(steps, options, asked, settings, environment)
    with opened as (run, expected), tempfile.TemporaryDirectory(prefix="axv-recall-") as scratch:
        python = install_python(Path(scratch) / "bin")
        described = read_json(run.result / RUN)
        judged = Judged(run, described)
        for step in steps:
            part = run.part(step)
            if not staged(part):
                try:
                    stage_main_text(part, main_text.entering(run.part(ABSTRACT).result, JUDGMENTS), described[step], options, environment)
                except AxvError as error:
                    raise RecallError(f"{error}; the Abstract step is done, so go on later with the same command and --resume {run.name}") from None
            agent = Agent(executable, described["model"], described["extra"], settings.steps[step].timeout, python)
            judged.reports[step], judged.signal = judge_step(step, part, environment, agent, options.concurrency or settings.concurrency)
            if judged.signal is not None or judged.reports[step]["ended"] != FINISHED:
                break
        return sum_up(judged, environment, expected)


def expectations(steps: Sequence[str], options: argparse.Namespace, environment: Environment, papers: list[str]) -> Expectations | None:
    if options.expect is None:
        return None
    return read_expectations(environment.directory / options.expect, papers, THROUGH_MAIN_TEXT if MAIN_TEXT in steps else NEXT_STEP)


def judge_step(step: str, part: Run, environment: Environment, agent: Agent, concurrency: int) -> tuple[dict[str, Any], int | None]:
    chunks = chunk_folders(part)
    passed_before = passed_chunks(part)
    invocations = read_invocations(part.result)
    invocations.append({"started_at": now(environment).isoformat(timespec="seconds"), "finished_at": None, "ended": None})
    write_invocations(part.result, invocations)
    if passed_before:
        environment.stderr.write(f"{TITLES[step]}: passed the check before, so not judged again: {', '.join(passed_before)}\n")
    waiting = [chunk for chunk in chunks if chunk.name not in passed_before]
    label = f"{TITLES[step]}: judging {counted(len(waiting), 'chunk')} of run {part.name}"
    judge = Judge(agent, part, lambda: now(environment), len(invocations))
    with signals_to(judge.interrupt):
        with task_board(environment.stderr, label, len(waiting)) as board:
            judge.judge(waiting, concurrency, board)
        return step_summary(step, judge, invocations, environment), judge.signal


def step_summary(step: str, judge: Judge, invocations: list[dict[str, Any]], environment: Environment) -> dict[str, Any]:
    part = judge.run
    names = [chunk.name for chunk in chunk_folders(part)]
    passed = passed_chunks(part)
    papers = read_jsonl(part.result / PAPERS)
    summary: dict[str, Any] = {"result": str(part.result), "work": str(part.work), "sessions": str(part.work / SESSIONS)}
    summary |= {"papers": len(papers), "chunks": len(names)}
    attempts = attempts_part(names, passed, judge.history, len(invocations))
    ended = outcome(attempts["states"], judge.signal)
    invocations[-1] |= {"finished_at": now(environment).isoformat(timespec="seconds"), "ended": ended}
    write_invocations(part.result, invocations)
    summary |= {"ended": ended, "invocations": invocations, "resumed": len(invocations) - 1, **attempts}
    if cannot := cannot_run_part(judge.history, len(invocations), part.name, judge.agent.model):
        summary["cannot_run"] = cannot
    judgments = judgments_of(part, passed)
    (part.result / JUDGMENTS).write_text(jsonl_text(judgments), encoding="utf-8")
    complete = len(passed) == len(names)
    summary |= {"complete": complete, "judgments": str(part.result / JUDGMENTS), "statistics": statistics_of(step, judgments, papers)}
    if not complete:
        summary["unjudged_papers"] = [paper["id"] for name in names if name not in passed for paper in read_jsonl(part.work / CHUNKS / name / PAPERS)]
    summary["finished_at"] = invocations[-1]["finished_at"]
    write_whole(part.result / SUMMARY, json_text(summary))
    return summary


def statistics_of(step: str, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    if step == ABSTRACT:
        return abstract.statistics(judgments, {paper["id"]: paper["title"] for paper in papers})
    return main_text.statistics(judgments, papers)


def sum_up(judged: Judged, environment: Environment, expected: Expectations | None) -> int:
    run, described, reports, signalled = judged.run, judged.described, judged.reports, judged.signal
    steps: list[str] = described["steps"]
    summary: dict[str, Any] = {"run": run.name, "result": str(run.result), "work": str(run.work)}
    summary |= {name: value for name, value in described.items() if name not in steps}
    for step in steps:
        summary[step] = {**described[step], **reports.get(step, {"ended": NOT_STARTED})}
    unfinished = [summary[step]["ended"] for step in steps if summary[step]["ended"] != FINISHED]
    ended = INTERRUPTED if signalled is not None else next(iter(unfinished), FINISHED)
    complete = all(reports.get(step, {}).get("complete") for step in steps)
    usage = {name: round(sum(report["usage"][name] for report in reports.values()), 6) for name in USAGE_FIELDS}
    summary |= {"ended": ended, "complete": complete, "usage": usage}
    if expected is not None:
        titles = {paper["id"]: paper["title"] for paper in read_jsonl(run.part(steps[0]).result / PAPERS)}
        summary["expectations"] = comparison(expected, outcomes_of(run, steps), titles)
    summary["finished_at"] = now(environment).isoformat(timespec="seconds")
    write_whole(run.result / SUMMARY, json_text(summary))
    write_result(environment.stdout, summary, readable)
    if ended != FINISHED:
        environment.stderr.write(unfinished_text(summary))
    if signalled is not None:
        return EXIT_SIGNALLED + signalled
    return EXIT_CODES.get(ended, 0)


def outcomes_of(run: Run, steps: Sequence[str]) -> dict[str, Outcome]:
    found: dict[str, Outcome] = {}
    for step in steps:
        path = run.part(step).result / JUDGMENTS
        rows = read_jsonl(path) if path.is_file() else []
        for row in rows:
            if step == ABSTRACT:
                reached = Outcome(step, abstract.enters_main_text(row), row["interest"], abstract.verdict(row))
            else:
                reached = Outcome(step, main_text.enters_ranking(row), row["verdict"], main_text.verdict(row))
            if reached.entered and step != steps[-1]:
                found.pop(row["id"], None)
                continue
            found[row["id"]] = reached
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


def choices_of(steps: Sequence[str], options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> dict[str, dict[str, Any]]:
    choices: dict[str, dict[str, Any]] = {}
    for step in steps:
        configured = settings.steps[step]
        instructions = given_path(environment, getattr(options, option(step, "instructions"))) or configured.instructions
        sizes = {name: getattr(options, option(step, name)) or default for name, default in configured.sizes.items()}
        choices[step] = {"instructions": str(instructions), **sizes}
    return choices


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def started(
    steps: Sequence[str], options: argparse.Namespace, asked: Asked, settings: RecallSettings, environment: Environment
) -> Generator[tuple[Run, Expectations | None]]:
    taste = given_path(environment, options.taste) or settings.taste
    choices = choices_of(steps, options, settings, environment)
    if missing := [str(path) for path in (taste, *(Path(chosen["instructions"]) for chosen in choices.values())) if not path.is_file()]:
        raise RecallError(f"no such file: {', '.join(missing)}")
    if steps[0] == ABSTRACT:
        batch = batch_of(asked, options, environment)
        papers: list[dict[str, Any]] = [dict(paper) for paper in batch.papers]
        source, withdrawn, origin = batch.source, batch.withdrawn, None
    else:
        origin = abstract_run(asked, options, settings, environment)
        papers = main_text_papers(asked, origin, options, environment)
        source, withdrawn = asked.source, None
    expected = expectations(steps, options, environment, [paper["id"] for paper in papers])
    if withdrawn:
        environment.stderr.write(f"Left out {counted(len(withdrawn), 'withdrawn paper')}: {', '.join(paper['id'] for paper in withdrawn)}\n")
    began = now(environment)
    run = new_run(settings.folder, asked.label, began)
    announce(run, "Started", environment)
    with removed_unless_whole(run):
        run.work.mkdir(parents=True)
    with locked(run, began):
        with removed_unless_whole(run):
            for step in steps:
                kept = run.part(step).result / KEPT_SKILL
                instructions = Path(choices[step]["instructions"])
                keep_skill(step, kept, taste, instructions)
                if problems := guideline_problems(kept, taste, instructions):
                    raise RecallError("; ".join(problems))
                choices[step]["instructions_sha256"] = sha256_of(instructions)
            described: dict[str, Any] = {
                **source,
                "steps": list(steps),
                "model": options.model or settings.model,
                "extra": options.extra,
                "taste": str(taste),
                "taste_sha256": sha256_of(taste),
                "started_at": began.isoformat(timespec="seconds"),
                "papers": len(papers),
                **choices,
            }
            if withdrawn is not None:
                described["withdrawn"] = [{name: paper.get(name) for name in WITHDRAWN_FIELDS} for paper in withdrawn]
            if steps[0] == MAIN_TEXT:
                described["from"] = None if origin is None else str(origin)
            (run.result / RUN).write_text(json_text(described), encoding="utf-8")
            if steps[0] == ABSTRACT:
                abstract.stage_abstract(run.part(ABSTRACT), papers, choices[ABSTRACT])
            else:
                stage_main_text(run.part(MAIN_TEXT), papers, choices[MAIN_TEXT], options, environment)
        yield run, expected


def stage_main_text(part: Run, papers: Sequence[Mapping[str, Any]], sizes: Mapping[str, int], options: argparse.Namespace, environment: Environment) -> None:
    with status_line(environment.stderr, f"Obtaining the main text of {counted(len(papers), 'paper')}") as say:
        texts, missing = main_text.obtain_texts(papers, options.config, environment, say)
    if missing:
        environment.stderr.write(f"No main text, so not judged: {', '.join(missing)}\n")
    main_text.stage_main_text(part, texts, missing, papers, sizes)


def finished_abstract(run: Path) -> bool:
    summary = run / ABSTRACT / SUMMARY
    return summary.is_file() and read_json(summary).get("complete") is True


def abstract_run(asked: Asked, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path | None:
    named = source_run(options, settings, environment)
    if named is not None:
        if not finished_abstract(named):
            raise RecallError(f"{named} is not a run whose Abstract step judged every paper")
        return named
    if asked.day is None:
        return None
    runs = settings.folder / RESULTS / asked.label
    found = next((run for run in sorted(runs.iterdir(), reverse=True) if finished_abstract(run)), None) if runs.is_dir() else None
    if found is None:
        raise RecallError(f"no run in {runs} has an Abstract step that judged every paper; make one with axv recall abstract {asked.day.isoformat()}")
    return found


def source_run(options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path | None:
    if options.source_run is None:
        return None
    folder = (environment.directory / options.source_run).resolve()
    if folder.is_dir():
        return folder
    try:
        return named_run(settings.folder, options.source_run).run.result
    except StatusError as error:
        raise RecallError(f"{error}; no folder of that name exists either") from None


def main_text_papers(asked: Asked, origin: Path | None, options: argparse.Namespace, environment: Environment) -> list[dict[str, Any]]:
    if asked.day is not None and origin is not None:
        return main_text.entering(origin / ABSTRACT, JUDGMENTS)
    questions = {} if origin is None else {row["id"]: row["question"] for row in read_jsonl(origin / ABSTRACT / JUDGMENTS)}
    found = catalog_papers(asked, options, environment)
    return [{"id": paper, "title": found[paper]["title"], "question": questions.get(paper)} for paper in asked.ids]


def announce(run: Run, doing: str, environment: Environment) -> None:
    named = f"{run.label}/{run.name}"
    environment.stderr.write(f"{doing} run {named}; axv recall status {named} shows how it goes\n")
    environment.stderr.flush()


@contextmanager
def resumed(
    steps: Sequence[str], options: argparse.Namespace, asked: Asked, settings: RecallSettings, environment: Environment
) -> Generator[tuple[Run, Expectations | None]]:
    run = resumed_run(steps, options, asked, settings, environment)
    expected = expectations(steps, options, environment, [paper["id"] for paper in read_jsonl(run.part(steps[0]).result / PAPERS)])
    announce(run, "Going on with", environment)
    with locked(run, now(environment)):
        yield run, expected


def resumed_run(steps: Sequence[str], options: argparse.Namespace, asked: Asked, settings: RecallSettings, environment: Environment) -> Run:
    run = Run.at(settings.folder, asked.label, options.resume)
    if not (run.result / RUN).is_file() or not run.work.is_dir():
        raise RecallError(f"no run named {options.resume} is in {run.result.parent}")
    described = read_json(run.result / RUN)
    if described["steps"] != list(steps):
        made_by = next(name for name, chosen in COMMANDS.items() if list(chosen) == described["steps"])
        raise RecallError(f"{run.name} was made by axv recall {made_by}; go on with it by the same command")
    if source_text(described) != source_text(asked.source):
        raise RecallError(f"{run.name} judged {source_text(described)}, not {source_text(asked.source)}")
    kept: dict[str, tuple[Any, Any]] = {
        "model": (options.model, described["model"]),
        "extra": (options.extra, described["extra"]),
        "taste": (str(taste) if (taste := given_path(environment, options.taste)) else None, described["taste"]),
    }
    if MAIN_TEXT in steps and described.get("from") is not None:
        kept["from"] = (str(origin) if (origin := source_run(options, settings, environment)) else None, described["from"])
    for step in steps:
        given = {"instructions": str(path) if (path := given_path(environment, getattr(options, option(step, "instructions")))) else None}
        given |= {name: getattr(options, option(step, name)) for name in SIZES[step]}
        kept |= {option(step, name): (value, described[step][name]) for name, value in given.items()}
    for name, (given, recorded) in kept.items():
        if given is not None and given != recorded:
            raise RecallError(f"{run.name} was started with {name.replace('_', ' ')} {recorded}; a resumed run keeps it, so leave the option out")
    return run


def source_text(source: Mapping[str, Any]) -> str:
    if "date" in source:
        return f"the batch of {source['date']}"
    return f"papers {', '.join(sorted(source['ids']))}"


def now(environment: Environment) -> datetime:
    return environment.now().astimezone(UTC)


def catalog_papers(asked: Asked, options: argparse.Namespace, environment: Environment) -> dict[str, dict[str, Any]]:
    catalog = local_directory(None, options.config, environment)
    files = Store(catalog).data_files()
    if not files:
        raise RecallError(f"{catalog} holds no catalog; bring it here with axv catalog pull")
    found = named_papers(files, asked.ids)
    if missing := [paper for paper in asked.ids if paper not in found]:
        raise RecallError(
            f"the catalog in {catalog} does not hold {', '.join(missing)}; it holds the papers of its categories since its start,"
            " as of its last axv catalog pull"
        )
    return found


def batch_of(asked: Asked, options: argparse.Namespace, environment: Environment) -> Batch:
    if asked.day is None:
        found = catalog_papers(asked, options, environment)
        return Batch(asked.label, asked.source, [found[paper] for paper in asked.ids])
    catalog = local_directory(None, options.config, environment)
    files = Store(catalog).data_files()
    if not files:
        raise RecallError(f"{catalog} holds no catalog; bring it here with axv catalog pull")
    chosen = batch_papers(files, asked.day)
    if not chosen.papers:
        raise RecallError(f"the catalog in {catalog} holds no paper of the batch of {asked.day.isoformat()}; bring it up to date with axv catalog pull")
    return Batch(asked.label, asked.source, chosen.papers, chosen.withdrawn)
