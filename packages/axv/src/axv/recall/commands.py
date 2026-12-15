import argparse
import fcntl
import json
import os
import signal
import tempfile
import threading
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime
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
from axv.progress import task_board
from axv.recall.asked import Asked, asked_of
from axv.recall.batch import batch_papers, named_papers
from axv.recall.config import RecallSettings, read_settings
from axv.recall.expectations import Expectations, comparison, read_expectations
from axv.recall.history import read_invocations, write_invocations
from axv.recall.sessions import LIMIT, Agent, Judge, counted, find_agentrun, guideline_problems, install_python, passed_chunks
from axv.recall.stage import CHUNKS, PAPERS, RUN, Batch, Choices, Run, chunk_folders, json_text, jsonl_text, read_jsonl, stage
from axv.recall.summary import (
    CANNOT_RUN,
    JUDGMENTS,
    SUMMARY,
    UNFINISHED,
    attempts_part,
    cannot_run_part,
    judgments_of,
    outcome,
    statistics,
    unfinished_text,
)
from axv.recall.view import readable

EXIT_USAGE = 2
EXIT_UNFINISHED = 3
EXIT_LIMITED = 4
EXIT_CANNOT_RUN = 5
EXIT_SIGNALLED = 128
EXIT_CODES = {UNFINISHED: EXIT_UNFINISHED, LIMIT: EXIT_LIMITED, CANNOT_RUN: EXIT_CANNOT_RUN}
LOCK = "lock"
RUN_EPILOG = f"""\
where the results go:
  dir in the [recall] section of the config (~/.cache/axv/recall without it)
  holds every run. A run of DATE is runs/date-DATE/RUN/ in it, and a run of
  named papers is runs/papers-HASH/RUN/, where HASH stands for the set of
  papers and RUN is the time it started.
  There, summary.json is what stdout shows, judgments.jsonl holds every
  judgment once all chunks pass the check, and attempts.jsonl and logs/ record
  each attempt of each agent. work/ beside runs/ holds the folders the agents
  work in.

exit codes:
  0    every chunk passed the check; the judgments are written
  1    axv could not start judging: a wrong config, input or run, or no agentrun
  2    the command line is wrong
  {EXIT_UNFINISHED}    some chunk failed all its attempts; --resume tries it again
  {EXIT_LIMITED}    the agents reached their usage limit; --resume once it resets
  {EXIT_CANNOT_RUN}    the agents cannot run here: the sandbox cannot start, or the model is unknown
  130  interrupted by Ctrl-C (143 by SIGTERM); --resume goes on
"""
EXPECT_HELP = """\
expectations:
  --expect FILE compares the judgments with what each paper should get. Each
  line of FILE names a paper, then "in" if it should enter Ranking (want,
  unsure or cannot judge) or "out" if it should not (no); # starts a note:
    2606.05633 out   # withdrawn
    2606.03770 in
  A file named as a TARGET is read the same way, one paper at the start of
  each line, so one file can name the papers and hold their expectations.
"""


class RecallError(AxvError):
    pass


def configure(commands: Any) -> None:  # noqa: ANN401
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    recall = commands.add_parser("recall", help="sort papers by their title and abstract, with agents that follow a guideline")
    recall_commands = recall.add_subparsers(dest="recall_command", required=True, metavar="COMMAND")
    running = recall_commands.add_parser(
        "run",
        parents=[shared],
        help="judge every paper, one agent for each chunk, and sum up the judgments",
        description="Judge every paper, one agent for each chunk, and sum up the judgments.",
        epilog=EXPECT_HELP + "\n" + RUN_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    running.add_argument(
        "asked",
        nargs="+",
        metavar="DATE | TARGET",
        help=(
            "the day of a batch, written YYYY-MM-DD or YYYYMMDD: the new papers submitted from 14:00 New York time on the weekday before"
            " to 14:00 on DATE, less those withdrawn; or the papers to judge, each an arXiv identifier, an arxiv.org address,"
            f" or a file that lists them, one at the start of each line; {STDIN} reads them one per line"
        ),
    )
    running.add_argument("--resume", metavar="RUN", help="go on with this earlier run of the same papers, named as in the summary")
    running.add_argument("--guideline", type=Path, metavar="FILE", help="the guideline the agents judge by; otherwise guideline in the config")
    running.add_argument("--expect", type=Path, metavar="FILE", help="compare the judgments with the expectations in FILE; see expectations below")
    running.add_argument("--model", metavar="NAME", help="the model of the agents, as agentrun takes it; otherwise model in the config")
    running.add_argument("--extra", metavar="TEXT", help="a request for this run, which the agents follow over the guideline")
    running.add_argument("--chunk-size", type=positive, metavar="N", help="the papers one agent judges; otherwise chunk_size in the config")
    running.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in the config")
    running.set_defaults(run=run_recall)


def positive(text: str) -> int:
    if not text.isdigit() or int(text) < 1:
        raise argparse.ArgumentTypeError(f"{text} is not a whole number of at least 1")
    return int(text)


def run_recall(options: argparse.Namespace, environment: Environment) -> int:
    try:
        asked = asked_of(options.asked, environment.stdin, environment.directory)
    except TargetError as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_USAGE
    settings = read_settings(options.config, environment)
    executable = find_agentrun(environment.variables)
    if options.resume:
        run = resumed(options, asked, settings.folder, environment)
        expected = expectations(options, environment, [paper["id"] for paper in read_jsonl(run.result / PAPERS)])
    else:
        batch = batch_of(asked, options, environment)
        expected = expectations(options, environment, [paper["id"] for paper in batch.papers])
        run = started(batch, options, settings, environment)
    with locked(run), tempfile.TemporaryDirectory(prefix="axv-recall-") as scratch:
        agent = Agent(executable, "", None, settings.timeout, install_python(Path(scratch) / "bin"))
        return judge_run(run, environment, agent, options.concurrency or settings.concurrency, expected)


def expectations(options: argparse.Namespace, environment: Environment, papers: list[str]) -> Expectations | None:
    return None if options.expect is None else read_expectations(environment.directory / options.expect, papers)


def judge_run(run: Run, environment: Environment, agent: Agent, concurrency: int, expected: Expectations | None) -> int:
    described = json.loads((run.result / RUN).read_text(encoding="utf-8"))
    agent = replace(agent, model=described["model"], extra=described["extra"])
    chunks = chunk_folders(run)
    passed_before = passed_chunks(run)
    invocations = read_invocations(run.result)
    invocation = {"started_at": now(environment).isoformat(timespec="seconds"), "finished_at": None, "ended": None}
    invocations.append(invocation)
    write_invocations(run.result, invocations)
    if passed_before:
        environment.stderr.write(f"Passed the check before, so not judged again: {', '.join(passed_before)}\n")
    waiting = [chunk for chunk in chunks if chunk.name not in passed_before]
    label = f"Judging {counted(len(waiting), 'chunk')} of run {run.name}"
    judge = Judge(agent, run, lambda: now(environment), len(invocations))
    with signals_to(judge.interrupt):
        with task_board(environment.stderr, label, len(waiting)) as board:
            judge.judge(waiting, concurrency, board)
        return sum_up(described, judge, invocations, environment, expected)


def sum_up(described: dict[str, Any], judge: Judge, invocations: list[dict[str, Any]], environment: Environment, expected: Expectations | None) -> int:
    run = judge.run
    names = [chunk.name for chunk in chunk_folders(run)]
    passed = passed_chunks(run)
    summary: dict[str, Any] = {"run": run.name, "result": str(run.result), "work": str(run.work), **described, "chunks": len(names)}
    part = attempts_part(names, passed, judge.history, len(invocations))
    ended = outcome(part["states"], judge.signal)
    invocations[-1] |= {"finished_at": now(environment).isoformat(timespec="seconds"), "ended": ended}
    write_invocations(run.result, invocations)
    summary |= {"ended": ended, "invocations": invocations, "resumed": len(invocations) - 1, **part}
    if cannot := cannot_run_part(judge.history, len(invocations), run.name, described["model"]):
        summary["cannot_run"] = cannot
    judgments = judgments_of(run, passed)
    (run.result / JUDGMENTS).write_text(jsonl_text(judgments), encoding="utf-8")
    titles = {paper["id"]: paper["title"] for paper in read_jsonl(run.result / PAPERS)}
    complete = len(passed) == len(names)
    summary |= {"complete": complete, "judgments": str(run.result / JUDGMENTS), "statistics": statistics(judgments, titles)}
    if not complete:
        summary["unjudged_papers"] = [paper["id"] for name in names if name not in passed for paper in read_jsonl(run.work / CHUNKS / name / PAPERS)]
    if expected is not None:
        summary["expectations"] = comparison(expected, judgments, titles)
    summary["finished_at"] = invocations[-1]["finished_at"]
    (run.result / SUMMARY).write_text(json_text(summary), encoding="utf-8")
    write_result(environment.stdout, summary, readable)
    if not complete:
        environment.stderr.write(unfinished_text(summary))
    if judge.signal is not None:
        return EXIT_SIGNALLED + judge.signal
    return EXIT_CODES.get(ended, 0)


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


@contextmanager
def locked(run: Run) -> Generator[None]:
    with (run.work / LOCK).open("a+", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            lock.seek(0)
            raise RecallError(f"another axv (process {lock.read().strip() or 'unknown'}) is judging run {run.name}; wait for it to end, or stop it") from None
        lock.seek(0)
        lock.truncate()
        lock.write(str(os.getpid()))
        lock.flush()
        yield


def started(batch: Batch, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Run:
    guideline = guideline_of(options, settings, environment)
    if problems := guideline_problems(guideline):
        raise RecallError("; ".join(problems))
    choices = Choices(options.model or settings.model, options.extra, options.chunk_size or settings.chunk_size, settings.page_size)
    if batch.withdrawn:
        environment.stderr.write(f"Left out {counted(len(batch.withdrawn), 'withdrawn paper')}: {', '.join(paper['id'] for paper in batch.withdrawn)}\n")
    return stage(batch, settings.folder, guideline, choices, now(environment))


def guideline_of(options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path:
    return settings.guideline if options.guideline is None else (environment.directory / options.guideline).resolve()


def resumed(options: argparse.Namespace, asked: Asked, folder: Path, environment: Environment) -> Run:
    run = Run.at(folder, asked.label, options.resume)
    if not (run.result / RUN).is_file() or not run.work.is_dir():
        raise RecallError(f"no run named {options.resume} is in {run.result.parent}")
    described = json.loads((run.result / RUN).read_text(encoding="utf-8"))
    if source_text(described) != source_text(asked.source):
        raise RecallError(f"{run.name} judged {source_text(described)}, not {source_text(asked.source)}")
    kept = {"model": options.model, "extra": options.extra, "chunk_size": options.chunk_size}
    if options.guideline is not None:
        kept["guideline"] = str(guideline_of(options, read_settings(options.config, environment), environment))
    for name, given in kept.items():
        if given is not None and given != described[name]:
            raise RecallError(f"{run.name} was started with {name} {described[name]}; a resumed run keeps it, so leave out --{name.replace('_', '-')}")
    return run


def source_text(source: Mapping[str, Any]) -> str:
    if "date" in source:
        return f"the batch of {source['date']}"
    return f"papers {', '.join(sorted(source['ids']))}"


def now(environment: Environment) -> datetime:
    return environment.now().astimezone(UTC)


def batch_of(asked: Asked, options: argparse.Namespace, environment: Environment) -> Batch:
    catalog = local_directory(None, options.config, environment)
    files = Store(catalog).data_files()
    if not files:
        raise RecallError(f"{catalog} holds no catalog; bring it here with axv catalog pull")
    if asked.day is None:
        found = named_papers(files, asked.ids)
        if missing := [paper for paper in asked.ids if paper not in found]:
            raise RecallError(
                f"the catalog in {catalog} does not hold {', '.join(missing)}; it holds the papers of its categories since its start,"
                " as of its last axv catalog pull"
            )
        return Batch(asked.label, asked.source, [found[paper] for paper in asked.ids])
    chosen = batch_papers(files, asked.day)
    if not chosen.papers:
        raise RecallError(f"the catalog in {catalog} holds no paper of the batch of {asked.day.isoformat()}; bring it up to date with axv catalog pull")
    return Batch(asked.label, asked.source, chosen.papers, chosen.withdrawn)
