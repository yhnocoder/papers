import argparse
from collections.abc import Mapping, Sequence
from functools import partial
from typing import Any

from axv.common.environment import Environment
from axv.common.exits import EXIT_CODES_HELP
from axv.common.help import DescribedHelpFormatter, filled
from axv.common.progress import task_board
from axv.pipeline.runtime.agents.history import read_invocations, write_invocations
from axv.pipeline.runtime.agents.judge import CANNOT_START
from axv.pipeline.runtime.command import Judged, common_options, dry_run, now, read_described, request_of, resumed, scope_text, signals_to, started, sum_up
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.publishing import published_at_end
from axv.pipeline.runtime.results import carried_over
from axv.pipeline.runtime.runs import Run, json_text, read_jsonl, recorded, write_whole
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.runtime.summary import SUMMARY, attempts_part, outcome
from axv.pipeline.translate import STAGE
from axv.pipeline.translate.step import translations
from axv.pipeline.translate.tongtu import TONGTU_SOURCE, find_tongtu
from axv.pipeline.translate.translator import PDF, TRANSLATIONS, Translator
from axv.skills.checking import PAPERS

TIMEOUT = "timeout"
FORMS = """\
  DATE           every paper the current Curate result of DATE made Featured
  DATE ID ...    these papers of DATE; the result is the current result of
                 the day with these papers replaced
  ID ... | FILE  papers outside any day, at the latest version the catalog
                 holds; such a run stays on this machine
  Each paper is translated by tongtu, at the version whose main text Main
  text read, in the mode its config.toml names as default. tongtu fetches
  the source first; a paper that arXiv holds only as a PDF is not translated.
  A paper that tongtu fails on is not translated either: the run keeps the
  reason, and neither the run nor a resumed run tries it again.
"""
EPILOG = f"""\
where the results go:
  dir in the [pipeline] section of the config (~/.cache/axv without it) holds
  {STAGE}/. A run of DATE is {STAGE}/runs/date-DATE/RUN/ there, and a run of
  papers outside any day is {STAGE}/runs/papers-HASH/RUN/. In it, run.json
  holds what the run was started with and summary.json what stdout shows; a
  path they hold is relative to dir when it lies inside dir. In its {STAGE}/
  folder, {TRANSLATIONS} holds each paper that ended: whether it was
  translated, the PDF in {PDF}/ or the reason it was not, and the tokens and
  cost of its sessions; attempts.jsonl and logs/ record each time tongtu
  ran. The working folder tongtu kept for each paper is under work/ beside
  runs/, at the same names, in {STAGE}/chunks/ID/. tongtu itself is
  {TONGTU_SOURCE}.

"""


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    step = flow.commands[STAGE][0]
    parser = commands.add_parser(
        STAGE,
        help="alongside reading: translate each Featured paper into Chinese",
        description=filled("Translate each paper that Curate made Featured into Chinese with tongtu, and keep the PDF it makes."),
        epilog=scope_text(FORMS) + "\n" + EPILOG + EXIT_CODES_HELP,
        formatter_class=DescribedHelpFormatter,
    )
    common_options(parser, STAGE, agents=False, publish="; the PDFs go to the bucket of translations")
    parser.set_defaults(run=partial(run_translate, flow, step))


def run_translate(flow: Flow, step: Step, options: argparse.Namespace, environment: Environment) -> int:
    request = request_of(flow, [step], options, environment)
    if options.dry_run:
        return dry_run(request)
    executable = find_tongtu(environment.variables)
    opened = resumed(request) if request.resumed is not None else started(request, {step.name: {TIMEOUT: request.settings.steps[step.name].timeout}})
    with opened as (run, _expected):
        described = read_described(run, [step])
        judged = Judged(run, described)
        part = run.part(step.name)
        invocations = read_invocations(part.result)
        invocations.append({"started_at": now(environment).isoformat(timespec="seconds"), "finished_at": None, "ended": None})
        write_invocations(part.result, invocations)
        translator = Translator(executable, part, lambda: now(environment), len(invocations), described[step.name][TIMEOUT])
        judged.reports[step.name] = translate_step(step, translator, invocations, options.concurrency or request.settings.concurrency, environment)
        judged.signal = translator.signal
        if judged.reports[step.name]["complete"]:
            carried_over(run, step)
        code = sum_up(flow, judged, [step], environment, None)
        if options.publish:
            published_at_end(request, run, [step])
        return code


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
        resume = f"axv {STAGE} --resume {Run.of(part.result.parent).full_name}"
        fix = f"This is about the machine, not the papers: install tongtu ({TONGTU_SOURCE}) or put it in PATH, then go on with {resume}"
        summary["cannot_run"] = {"blocker": blocked.blocker, "detail": blocked.detail, "fix": fix}
    complete = len(passed) == len(names)
    summary |= {"complete": complete, **step.sum_up(part, translations(part, papers), papers)}
    if not complete:
        summary["unjudged_papers"] = [name for name in names if name not in passed]
    summary["finished_at"] = invocations[-1]["finished_at"]
    write_whole(part.result / SUMMARY, json_text(summary))
    return summary
