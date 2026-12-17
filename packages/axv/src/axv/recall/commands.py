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
from axv.recall import abstract, curate, main_text, status_command
from axv.recall.asked import Asked, asked_of
from axv.recall.batch import batch_papers, named_papers
from axv.recall.config import CURATE_MODEL, SECTIONS, SIZES, RecallSettings, read_settings
from axv.recall.expectations import (
    ENTERS,
    NEXT_STEP,
    STAYS_OUT,
    THROUGH_CURATE,
    THROUGH_MAIN_TEXT,
    Expectations,
    Outcome,
    comparison,
    read_expectations,
)
from axv.recall.history import USAGE_FIELDS, read_invocations, write_invocations
from axv.recall.lock import locked
from axv.recall.sessions import INTERRUPTED, LIMIT, SESSIONS, Agent, Judge, counted, find_agentrun, guideline_problems, install_python, passed_chunks
from axv.recall.skill import (
    ABSTRACT,
    CURATE,
    MAIN_TEXT,
    PICK,
    RECALL_COMMANDS,
    REVIEW,
    STEPS,
    TITLES,
    command_of,
    copied_skill,
    instructions_key,
    keep_skill,
    kept_folder,
    skills_of,
)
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
    CURATE: """\
the papers it reads:
  The papers that the Main text step of an earlier run judged: for DATE, all
  of them; for named papers, those papers. That run is the one --from names,
  or else the latest run of the same DATE or papers whose Main text step
  judged every paper. The papers judged Interested go to two agents at once:
  one reads the main text of each Featured candidate and makes it Featured
  or keeps it Interested; the other goes through the rest of Interested one
  by one, reads the main text of those it is unsure of, and makes Featured
  the ones that are. Every other paper keeps the tier Main text gave it. Both
  read the main texts that Main text read, from the work folder of that run.
""",
}
IN_OUT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 in
"""
TIER_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 related+
    2606.05315 related
"""
MAIN_TEXT_TIERS_HELP = """\
    interested   Main text puts it in Interested: worth a full note
    related      Main text puts it in Related: in scope, but a summary of a
                 sentence or two is enough, or the taste cannot judge it
    out{run_out}
  A tier followed by + means that tier or above, in the order featured,
  interested, related, out: related+ is met by Interested and Related.
  Whether Main text marks a paper a Featured candidate is not compared.
  featured is decided by axv curate, so this command refuses it.
"""
EXPECT_HELP = {
    "run": (
        TIER_EXAMPLE,
        MAIN_TEXT_TIERS_HELP.format(run_out="          Abstract judges it no, or Main text finds it out of scope"),
    ),
    ABSTRACT: (
        IN_OUT_EXAMPLE,
        """\
    in       it enters Main text: want, unsure or cannot judge
    out      it does not: no
  The tiers are given by later steps, so this command refuses them.
""",
    ),
    MAIN_TEXT: (TIER_EXAMPLE, MAIN_TEXT_TIERS_HELP.format(run_out="          Main text finds it out of scope")),
    CURATE: (
        TIER_EXAMPLE.replace("related+", "featured"),
        """\
    featured     its final tier is Featured
    interested   its final tier is Interested
    related      its final tier is Related
    out          Main text found it out of scope
  A tier followed by + means that tier or above, in the order featured,
  interested, related, out: interested+ is met by Featured and Interested.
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
  of its own, {ABSTRACT}/, {MAIN_TEXT}/ or {CURATE}/: judgments.jsonl holds the
  judgments of the chunks that passed the check, and attempts.jsonl and logs/
  record each attempt of each agent. In {CURATE}/, the chunk {REVIEW} is the agent
  that reviews the Featured candidates and {PICK} the one that looks over
  Interested, and {curate.TIERED} holds the final tier of every paper that Main
  text judged. work/ beside runs/ holds the folders the agents work in, under
  the same names. sessions/ in the folder of a step there keeps the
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
            " and Main text reads the main text of each paper Abstract lets in and gives it a tier. Then sum up the judgments."
            f" axv {CURATE} goes on from here."
        ),
    ),
    ABSTRACT: (
        "only the Abstract step: judge the papers by their title and abstract",
        "Judge every paper by its title and abstract, one agent for each chunk, and sum up the judgments.",
    ),
    MAIN_TEXT: (
        "only the Main text step: judge the papers by their main text and give each a tier",
        "Judge each paper by its main text and give it a tier, one agent for each chunk, and sum up the judgments.",
    ),
    CURATE: (
        "after recall: decide which papers are Featured",
        (
            "Decide the Featured papers among those a Main text step judged Interested, with two agents at once: one reviews the Featured candidates,"
            " the other judges the rest of Interested one by one. Papers neither makes Featured keep the tier of Main text."
            " Then give every paper its final tier and sum up."
        ),
    ),
}
SKILL_HELP = {
    ABSTRACT: "how the Abstract step judges",
    MAIN_TEXT: "how the Main text step judges",
    REVIEW: "how the agent that reviews the Featured candidates judges",
    PICK: "how the agent that looks over the other Interested papers judges",
}


FROM_STEP = {MAIN_TEXT: ABSTRACT, CURATE: MAIN_TEXT}
MODEL_HELP = {
    "run": "model in [recall] of the config",
    ABSTRACT: "model in [recall] of the config",
    MAIN_TEXT: "model in [recall] of the config",
    CURATE: f"model in [{SECTIONS[CURATE]}] of the config, then {CURATE_MODEL}",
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
    shared = shared_options()
    recall = commands.add_parser("recall", help="sort the papers with agents: by their abstracts, then by their main text")
    steps = recall.add_subparsers(dest="recall_command", required=True, metavar="COMMAND")
    for name, chosen in RECALL_COMMANDS.items():
        add_command(steps, name, chosen, shared)
    status_command.configure(steps)
    add_command(commands, CURATE, (CURATE,), shared)


def shared_options() -> argparse.ArgumentParser:
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    shared.add_argument("asked", nargs="+", metavar="DATE | TARGET", help=ASKED_HELP)
    shared.add_argument("--resume", metavar="RUN", help="go on with this earlier run of the same papers, made by the same command, named as in the summary")
    shared.add_argument("--expect", type=Path, metavar="FILE", help="compare the judgments with the expectations in FILE; see expectations below")
    shared.add_argument("--extra", metavar="TEXT", help="a request for this run, which the agents follow over the taste and the instructions")
    shared.add_argument("--concurrency", type=positive, metavar="N", help="the agents at work at once; otherwise concurrency in the config")
    shared.add_argument("--taste", type=Path, metavar="FILE", help="what papers the reader wants, which every step judges by; otherwise taste in the config")
    return shared


def add_command(parsers: Any, name: str, chosen: Sequence[str], shared: argparse.ArgumentParser) -> None:  # noqa: ANN401
    summary, description = DESCRIPTIONS[name]
    parser = parsers.add_parser(
        name,
        parents=[shared],
        help=summary,
        description=description,
        epilog=DAY_HELP[name] + "\n" + EXPECT_TEXT.format(example=EXPECT_HELP[name][0], values=EXPECT_HELP[name][1]) + "\n" + RESULTS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--model", metavar="NAME", help=f"the model of the agents, as agentrun takes it; otherwise {MODEL_HELP[name]}")
    for step in chosen:
        for skill in skills_of(step):
            key = instructions_key(step, skill)
            parser.add_argument(
                "--instructions" if len(chosen) == 1 and skill == step else f"--{skill}-instructions",
                dest=option(step, key),
                type=Path,
                metavar="FILE",
                help=f"{SKILL_HELP[skill]}, beside the taste; otherwise {key} in [{SECTIONS[step]}] of the config",
            )
        if len(chosen) == 1 and SIZES[step]:
            parser.add_argument(
                "--chunk-size",
                dest=option(step, "chunk_size"),
                type=positive,
                metavar="N",
                help=f"the most papers one agent judges; otherwise chunk_size in [{SECTIONS[step]}] of the config, then {SIZES[step]['chunk_size']}",
            )
    if name in FROM_STEP:
        parser.add_argument(
            "--from",
            dest="source_run",
            metavar="RUN",
            help=(
                f"the run whose {TITLES[FROM_STEP[name]]} step gives the papers: LABEL/RUN, RUN alone when no other run has that name, or the folder of the run"
            ),
        )
    if name == MAIN_TEXT:
        parser.add_argument(
            "--chunk-chars",
            dest=option(MAIN_TEXT, "chunk_chars"),
            type=positive,
            metavar="N",
            help=(
                "the most characters of main text one agent reads, though a longer paper gets a chunk of its own;"
                f" otherwise chunk_chars in [{SECTIONS[MAIN_TEXT]}] of the config, then {SIZES[MAIN_TEXT]['chunk_chars']}"
            ),
        )
    unasked = {option(step, name): None for step in STEPS for name in (*(instructions_key(step, skill) for skill in skills_of(step)), *SIZES[step])}
    parser.set_defaults(**unasked, source_run=None)
    parser.set_defaults(run=partial(run_recall, chosen))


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
            agent = Agent(executable, described["model"], described["extra"], settings.steps[step].timeout, python, copied_skill(step))
            judged.reports[step], judged.signal = judge_step(step, part, environment, agent, options.concurrency or settings.concurrency)
            if judged.signal is not None or judged.reports[step]["ended"] != FINISHED:
                break
        return sum_up(judged, environment, expected)


def expectations(steps: Sequence[str], options: argparse.Namespace, environment: Environment, papers: list[str]) -> Expectations | None:
    if options.expect is None:
        return None
    values = {ABSTRACT: NEXT_STEP, MAIN_TEXT: THROUGH_MAIN_TEXT, CURATE: THROUGH_CURATE}[steps[-1]]
    return read_expectations(environment.directory / options.expect, papers, values)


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
    summary |= {"complete": complete, "judgments": str(part.result / JUDGMENTS)}
    if step == CURATE:
        tiered = curate.final_tiers(papers, judgments)
        (part.result / curate.TIERED).write_text(jsonl_text(tiered), encoding="utf-8")
        summary |= {"tiers": str(part.result / curate.TIERED), "statistics": curate.statistics(tiered, judgments, papers)}
    else:
        summary["statistics"] = statistics_of(step, judgments, papers)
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
        path = run.part(step).result / (curate.TIERED if step == CURATE else JUDGMENTS)
        for row in read_jsonl(path) if path.is_file() else []:
            if step == ABSTRACT:
                entered = abstract.enters_main_text(row)
                if entered and step != steps[-1]:
                    found.pop(row["id"], None)
                    continue
                found[row["id"]] = Outcome(step, ENTERS if entered else STAYS_OUT, abstract.verdict(row))
            elif step == MAIN_TEXT:
                found[row["id"]] = Outcome(step, row["tier"], main_text.verdict(row))
            else:
                found[row["id"]] = Outcome(step, row["tier"], curate.verdict(row))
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
        instructions = {key: given_path(environment, getattr(options, option(step, key))) or path for key, path in configured.instructions.items()}
        sizes = {name: getattr(options, option(step, name)) or default for name, default in configured.sizes.items()}
        choices[step] = {**{key: str(path) for key, path in instructions.items()}, **sizes}
    return choices


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@contextmanager
def started(
    steps: Sequence[str], options: argparse.Namespace, asked: Asked, settings: RecallSettings, environment: Environment
) -> Generator[tuple[Run, Expectations | None]]:
    taste = given_path(environment, options.taste) or settings.taste
    choices = choices_of(steps, options, settings, environment)
    chosen_instructions = [Path(chosen[instructions_key(step, skill)]) for step, chosen in choices.items() for skill in skills_of(step)]
    if missing := [str(path) for path in (taste, *chosen_instructions) if not path.is_file()]:
        raise RecallError(f"no such file: {', '.join(missing)}")
    taken = taken_papers(steps[0], asked, options, settings, environment)
    papers, withdrawn, origin = taken.papers, taken.withdrawn, taken.origin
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
            keep_skills(run, steps, choices, taste)
            described: dict[str, Any] = {
                **taken.source,
                "steps": list(steps),
                "model": options.model or settings.steps[steps[0]].model,
                "extra": options.extra,
                "taste": str(taste),
                "taste_sha256": sha256_of(taste),
                "started_at": began.isoformat(timespec="seconds"),
                "papers": len(papers),
                **choices,
            }
            if withdrawn is not None:
                described["withdrawn"] = [{name: paper.get(name) for name in WITHDRAWN_FIELDS} for paper in withdrawn]
            if steps[0] != ABSTRACT:
                described["from"] = None if origin is None else str(origin)
            (run.result / RUN).write_text(json_text(described), encoding="utf-8")
            if steps[0] == ABSTRACT:
                abstract.stage_abstract(run.part(ABSTRACT), papers, choices[ABSTRACT])
            elif steps[0] == MAIN_TEXT:
                stage_main_text(run.part(MAIN_TEXT), papers, choices[MAIN_TEXT], options, environment)
            elif origin is not None:
                stage_curate(run.part(CURATE), papers, origin, options, environment)
        yield run, expected


@dataclass(frozen=True, slots=True)
class Taken:
    papers: list[dict[str, Any]]
    source: Mapping[str, Any]
    withdrawn: Sequence[Mapping[str, Any]] | None = None
    origin: Path | None = None


def taken_papers(first: str, asked: Asked, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Taken:
    if first == ABSTRACT:
        batch = batch_of(asked, options, environment)
        return Taken([dict(paper) for paper in batch.papers], batch.source, batch.withdrawn)
    if first == MAIN_TEXT:
        origin = abstract_run(asked, options, settings, environment)
        return Taken(main_text_papers(asked, origin, options, environment), asked.source, origin=origin)
    origin = main_text_run(asked, options, settings, environment)
    try:
        chosen = curate.taken(origin, JUDGMENTS, asked.ids)
    except curate.CurateError as error:
        raise RecallError(str(error)) from None
    if chosen.filtered_by_abstract:
        skipped = ", ".join(f"{paper} ({reason})" for paper, reason in chosen.filtered_by_abstract.items())
        environment.stderr.write(f"Skipped, because Abstract filtered them out and so they are not in scope: {skipped}\n")
    return Taken(chosen.papers, asked.source, origin=origin)


def keep_skills(run: Run, steps: Sequence[str], choices: dict[str, dict[str, Any]], taste: Path) -> None:
    for step in steps:
        for skill in skills_of(step):
            key = instructions_key(step, skill)
            kept = kept_folder(run.part(step).result / KEPT_SKILL, step, skill)
            instructions = Path(choices[step][key])
            keep_skill(step, skill, kept, taste, instructions)
            if problems := guideline_problems(kept, taste, instructions):
                raise RecallError("; ".join(problems))
            choices[step][f"{key}_sha256"] = sha256_of(instructions)


def stage_main_text(part: Run, papers: Sequence[Mapping[str, Any]], sizes: Mapping[str, int], options: argparse.Namespace, environment: Environment) -> None:
    with status_line(environment.stderr, f"Obtaining the main text of {counted(len(papers), 'paper')}") as say:
        texts, missing = main_text.obtain_texts(papers, options.config, environment, say)
    if missing:
        environment.stderr.write(f"No main text, so not judged: {', '.join(missing)}\n")
    main_text.stage_main_text(part, texts, missing, papers, sizes)


def stage_curate(part: Run, papers: Sequence[Mapping[str, Any]], origin: Path, options: argparse.Namespace, environment: Environment) -> None:
    looked_over = [paper["id"] for paper in curate.roles_of(papers).get(PICK, [])]
    found = catalog_papers(Asked(None, looked_over), options, environment) if looked_over else {}
    try:
        curate.stage_curate(part, papers, Run.of(origin).part(MAIN_TEXT), {paper: found[paper]["abstract"] for paper in looked_over})
    except curate.CurateError as error:
        raise RecallError(str(error)) from None


def finished(run: Path, step: str) -> bool:
    summary = run / step / SUMMARY
    return summary.is_file() and read_json(summary).get("complete") is True


def named_source(step: str, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path | None:
    named = source_run(options, settings, environment)
    if named is not None and not finished(named, step):
        raise RecallError(f"{named} is not a run whose {TITLES[step]} step judged every paper")
    return named


def latest_finished(step: str, asked: Asked, settings: RecallSettings, making: str) -> Path:
    runs = settings.folder / RESULTS / asked.label
    found = next((run for run in sorted(runs.iterdir(), reverse=True) if finished(run, step)), None) if runs.is_dir() else None
    if found is None:
        asked_text = asked.day.isoformat() if asked.day is not None else " ".join(asked.ids)
        article = "an" if step == ABSTRACT else "a"
        raise RecallError(f"no run in {runs} has {article} {TITLES[step]} step that judged every paper; make one with axv recall {making} {asked_text}")
    return found


def abstract_run(asked: Asked, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path | None:
    named = named_source(ABSTRACT, options, settings, environment)
    if named is not None or asked.day is None:
        return named
    return latest_finished(ABSTRACT, asked, settings, ABSTRACT)


def main_text_run(asked: Asked, options: argparse.Namespace, settings: RecallSettings, environment: Environment) -> Path:
    return named_source(MAIN_TEXT, options, settings, environment) or latest_finished(MAIN_TEXT, asked, settings, "run")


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
        made_by = command_of(described["steps"]) or f"an earlier axv, with the steps {', '.join(described['steps'])}"
        raise RecallError(f"{run.name} was made by {made_by}; go on with it by the same command")
    if source_text(described) != source_text(asked.source):
        raise RecallError(f"{run.name} judged {source_text(described)}, not {source_text(asked.source)}")
    kept: dict[str, tuple[Any, Any]] = {
        "model": (options.model, described["model"]),
        "extra": (options.extra, described["extra"]),
        "taste": (str(taste) if (taste := given_path(environment, options.taste)) else None, described["taste"]),
    }
    if described.get("from") is not None:
        kept["from"] = (str(origin) if (origin := source_run(options, settings, environment)) else None, described["from"])
    for step in steps:
        keys = [instructions_key(step, skill) for skill in skills_of(step)]
        given = {key: str(path) if (path := given_path(environment, getattr(options, option(step, key)))) else None for key in keys}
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
