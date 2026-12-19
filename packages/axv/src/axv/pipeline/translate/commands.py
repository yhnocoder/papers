import argparse
from collections.abc import Generator, Mapping, Sequence
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from typing import Any

from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.common.progress import task_board
from axv.papers.target import TargetError
from axv.pipeline.runtime.agents.history import read_invocations, write_invocations
from axv.pipeline.runtime.agents.judge import CANNOT_START
from axv.pipeline.runtime.agents.lock import locked
from axv.pipeline.runtime.asked import asked_of
from axv.pipeline.runtime.command import (
    EXIT_CANNOT_RUN,
    EXIT_UNFINISHED,
    EXIT_USAGE,
    Judged,
    Request,
    RunCommandError,
    announce,
    held_place,
    now,
    positive,
    signals_to,
    source_origin,
    source_run,
    source_text,
    sum_up,
)
from axv.pipeline.runtime.config import read_settings
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.runs import RUN, Run, json_text, new_run, read_json, read_jsonl, recorded, removed_unless_whole, write_whole
from axv.pipeline.runtime.step import Flow, Given, Step
from axv.pipeline.runtime.summary import SUMMARY, attempts_part, outcome
from axv.pipeline.translate import STAGE
from axv.pipeline.translate.step import translations
from axv.pipeline.translate.tongtu import TONGTU_SOURCE, find_tongtu
from axv.pipeline.translate.translator import PDF, TRANSLATIONS, Translator
from axv.skills.checking import PAPERS

TIMEOUT = "timeout"
EPILOG = f"""\
the papers it translates:
  The papers that the Curate step of an earlier run made Featured: for DATE,
  all of them; with --ids, only those of them. That run is the one --from
  names, or else the latest run of the same DATE whose Curate step judged
  every paper. Each paper is translated by tongtu, at the version whose
  main text the Main text step read, and in the mode its config.toml names
  as default. tongtu fetches the source first; a paper that arXiv holds
  only as a PDF is not translated. A paper that tongtu fails on is not
  translated either: the run keeps the reason, and neither the run nor a
  resumed run tries it again.

where the results go:
  dir in the [pipeline] section of the config (~/.cache/axv without it) holds
  {STAGE}/. A run of DATE is {STAGE}/runs/date-DATE/RUN/ there, and a run of
  named papers is {STAGE}/runs/papers-HASH/RUN/. In it, run.json holds what
  the run was started with and summary.json what stdout shows; a path they
  hold is relative to dir when it lies inside dir. In its {STAGE}/ folder,
  {TRANSLATIONS} holds each paper that ended: whether it was translated,
  the PDF in {PDF}/ or the reason it was not, and the tokens and cost of its
  sessions; attempts.jsonl and logs/ record each time tongtu ran. The
  working folder tongtu kept for each paper is under work/ beside runs/, at
  the same names, in {STAGE}/chunks/ID/.

exit codes:
  0    every paper was translated or has the reason it was not
  1    axv could not start: a wrong config, input or run
  2    the command line is wrong
  {EXIT_UNFINISHED}    tongtu did not say how some paper went; --resume tries it again
  {EXIT_CANNOT_RUN}    tongtu cannot be started; install it ({TONGTU_SOURCE}), then --resume
  130  interrupted by Ctrl-C (143 by SIGTERM); --resume goes on where tongtu stopped
"""


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    step = flow.commands[STAGE][0]
    parser = commands.add_parser(
        STAGE,
        help="after curate: translate each Featured paper into a Chinese PDF",
        description="Translate each paper that Curate made Featured into Chinese with tongtu, and keep the PDF it makes.",
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    parser.add_argument("asked", nargs="+", metavar="DATE | TARGET", help="the day of a batch, written YYYY-MM-DD or YYYYMMDD; or the papers to translate")
    parser.add_argument("--ids", nargs="+", metavar="ID", help="translate only these papers of DATE")
    parser.add_argument(
        "--from",
        dest="source_run",
        metavar="RUN",
        help="the run whose Curate step gives the papers: curate/LABEL/RUN, LABEL/RUN or RUN alone when no other run has that name, or the folder of the run",
    )
    parser.add_argument("--resume", metavar="RUN", help="go on with this earlier run of the same papers, named as when it started")
    parser.add_argument("--concurrency", type=positive, metavar="N", help="the papers translated at once; otherwise concurrency in [pipeline] of the config")
    parser.set_defaults(run=partial(run_translate, flow, step))


def run_translate(flow: Flow, step: Step, options: argparse.Namespace, environment: Environment) -> int:
    try:
        asked = asked_of(options.asked, environment.stdin, environment.directory, options.ids)
    except TargetError as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_USAGE
    settings = read_settings(options.config, environment, flow)
    request = Request(flow, [step], options, asked, settings, environment)
    executable = find_tongtu(environment.variables)
    with resumed(request) if options.resume else started(request) as run:
        described = read_json(run.result / RUN)
        judged = Judged(run, described)
        part = run.part(step.name)
        invocations = read_invocations(part.result)
        invocations.append({"started_at": now(environment).isoformat(timespec="seconds"), "finished_at": None, "ended": None})
        write_invocations(part.result, invocations)
        translator = Translator(executable, part, lambda: now(environment), len(invocations), described[step.name][TIMEOUT])
        judged.reports[step.name] = translate_step(step, translator, invocations, options.concurrency or settings.concurrency, environment)
        judged.signal = translator.signal
        return sum_up(flow, judged, [step], environment, None)


@contextmanager
def started(request: Request) -> Generator[Run]:
    step, asked, environment = request.steps[0], request.asked, request.environment
    origin = source_origin(request, step)
    given = Given(asked, request.options.config, environment, origin)
    papers = step.take(given).papers
    began = now(environment)
    run = new_run(request.settings.folder, step.stage, asked.label, began)
    announce(run, "Started", environment)
    with removed_unless_whole(run):
        run.work.mkdir(parents=True)
    with locked(run, began):
        with removed_unless_whole(run):
            chosen = {TIMEOUT: request.settings.steps[step.name].timeout}
            described = {**asked.source, "steps": [step.name], "started_at": began.isoformat(timespec="seconds"), "papers": len(papers), step.name: chosen}
            described["from"] = None if origin is None else recorded(origin, run.folder)
            (run.result / RUN).write_text(json_text(described), encoding="utf-8")
            step.prepare(run.part(step.name), papers, chosen, given)
        yield run


@contextmanager
def resumed(request: Request) -> Generator[Run]:
    step, options, asked, settings, environment = request.steps[0], request.options, request.asked, request.settings, request.environment
    run = Run.at(settings.folder, step.stage, asked.label, options.resume.removeprefix(f"{step.stage}/").removeprefix(f"{asked.label}/"))
    if not (run.result / RUN).is_file() or not run.work.is_dir():
        raise RunCommandError(f"no run named {options.resume} is in {run.result.parent}")
    described = read_json(run.result / RUN)
    if described["steps"] != [step.name]:
        raise RunCommandError(f"{run.name} was not made by axv {STAGE}; go on with it by the command that made it")
    if source_text(described) != source_text(asked.source):
        raise RunCommandError(f"{run.name} translated {source_text(described)}, not {source_text(asked.source)}")
    origin = source_run(step.source, options, settings, environment) if step.source is not None else None
    kept = held_place(described["from"], run)
    if origin is not None and origin.resolve() != kept:
        raise RunCommandError(f"{run.name} was started with from {kept}; a resumed run keeps it, so leave the option out")
    announce(run, "Going on with", environment)
    with locked(run, now(environment)):
        yield run


def translate_step(step: Step, translator: Translator, invocations: list[dict[str, Any]], concurrency: int, environment: Environment) -> dict[str, Any]:
    part = translator.part
    papers = read_jsonl(part.result / PAPERS)
    done = [paper["id"] for paper in papers if any(each.passed for each in translator.history.get(paper["id"], []))]
    if done:
        environment.stderr.write(f"{step.title}: ended before, so not tried again: {', '.join(done)}\n")
    waiting = [paper for paper in papers if paper["id"] not in done]
    with signals_to(translator.interrupt):
        with task_board(environment.stderr, f"{step.title}: translating {counted(len(waiting), 'paper')} of run {part.name}", len(waiting)) as board:
            translator.translate(waiting, concurrency, board)
        return step_report(step, papers, translator, invocations, environment)


def step_report(
    step: Step, papers: Sequence[Mapping[str, Any]], translator: Translator, invocations: list[dict[str, Any]], environment: Environment
) -> dict[str, Any]:
    part = translator.part
    names = [paper["id"] for paper in papers]
    passed = [name for name in names if any(each.passed for each in translator.history.get(name, []))]
    attempts = attempts_part(names, passed, translator.history, len(invocations))
    ended = outcome(attempts["states"], translator.signal)
    invocations[-1] |= {"finished_at": now(environment).isoformat(timespec="seconds"), "ended": ended}
    write_invocations(part.result, invocations)
    summary: dict[str, Any] = {"result": recorded(part.result, part.folder), "work": recorded(part.work, part.folder)}
    summary |= {"papers": len(papers), "chunks": len(names)}
    summary |= {"ended": ended, "invocations": invocations, "resumed": len(invocations) - 1, **attempts}
    if (blocked := translator.blocked) is not None and blocked.blocker == CANNOT_START:
        fix = f"This is about the machine, not the papers: install tongtu ({TONGTU_SOURCE}) or put it in PATH, then go on with --resume {part.name}"
        summary["cannot_run"] = {"blocker": blocked.blocker, "detail": blocked.detail, "fix": fix}
    complete = len(passed) == len(names)
    summary |= {"complete": complete, **step.sum_up(part, translations(part, papers), papers)}
    if not complete:
        summary["unjudged_papers"] = [name for name in names if name not in passed]
    summary["finished_at"] = invocations[-1]["finished_at"]
    write_whole(part.result / SUMMARY, json_text(summary))
    return summary
