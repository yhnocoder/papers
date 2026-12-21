import argparse
from functools import partial
from pathlib import Path
from typing import Any

from axv.common.environment import Environment
from axv.common.errors import AxvError, UsageError
from axv.common.exits import EXIT_CODES_HELP
from axv.common.help import DescribedHelpFormatter, filled
from axv.common.output import write_result
from axv.common.uploads import Context
from axv.papers.config import cache_folder
from axv.pipeline.runtime.asked import day_of
from axv.pipeline.runtime.command import CONFIG_HELP
from axv.pipeline.runtime.config import read_settings
from axv.pipeline.runtime.publishing import carried_out, planned
from axv.pipeline.runtime.results import Results, latest_whole
from axv.pipeline.runtime.step import Flow

EPILOG = """\
what it writes:
  The current result of each stage of DATE on this machine, its latest
  complete run of DATE, to runs/DATE/STEP/ in the pool bucket. For each step
  it writes the record of the run to records/RUN.tar.gz (with the input of
  each paper, the logs and what the agents left), then the files of the
  result, and last summary.json, which readers go by. With them go the arXiv
  HTML (gzipped) or PDF of the papers that Main text read, to papers/IDvN/
  when the bucket lacks them; the Chinese PDFs of Translate, to the bucket of
  translations; and the edition of Compose, to editions/DATE/, with the
  glossary its run merged when that run read the glossary of ~/.cache/axv. A
  result the bucket already holds is left as it is. To publish one stage as
  soon as it is done instead, add --publish when running it.

  Nothing is written when any of these holds: a result was made with code
  that was not committed, or does not record its code (unless
  --allow-unrecorded); the result in the bucket is no longer the one a result
  started from; or a result was made from another result of an earlier stage
  than the one in place.

  The buckets are named in [pipeline.remote] of the config; the credentials
  come from the environment, or else from the file credentials there names
  (~/.config/axv/r2-write.env without it).

"""


class PublishCommandError(AxvError):
    pass


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    parser = commands.add_parser(
        "publish",
        help="publish the results of DATE that ran without --publish",
        description=filled("Publish to the buckets the current result of each stage of DATE on this machine, the whole day at once."),
        epilog=EPILOG + EXIT_CODES_HELP,
        formatter_class=DescribedHelpFormatter,
    )
    parser.add_argument("date", metavar="DATE", help="the day arXiv lists the batch under, written YYYY-MM-DD")
    parser.add_argument("--dry-run", action="store_true", help="list what would be written, asking the buckets what they hold but writing nothing")
    parser.add_argument("--allow-unrecorded", action="store_true", help="publish runs from before axv recorded the code a run ran with")
    parser.add_argument("--config", type=Path, metavar="PATH", help=CONFIG_HELP)
    parser.set_defaults(run=partial(run_publish, flow))


def run_publish(flow: Flow, options: argparse.Namespace, environment: Environment) -> int:
    day = day_of(options.date)
    settings = read_settings(options.config, environment, flow)
    if settings.remote is None:
        raise UsageError("the config names no buckets; name them in [pipeline.remote] as pool and translations")
    date = day.isoformat()
    chosen = [(found, step) for step in flow.steps.values() if (found := latest_whole(settings.folder, step, date)) is not None]
    if not chosen:
        raise PublishCommandError(f"this machine holds no complete result of {date} in {settings.folder}; run the stages of {date} first")
    results = Results(flow.steps, settings.folder, settings.remote, environment.stderr)
    context = Context(cache_folder(None, options.config, environment), environment.cache, environment.stderr)
    plan = planned(results, chosen, settings.remote, context, allow_unrecorded=options.allow_unrecorded)
    if not options.dry_run:
        carried_out(plan, environment.stderr)
    write_result(environment.stdout, {"dry_run": options.dry_run, "date": date, "results": {step.name: found.name for found, step in chosen}, **plan.shown()})
    return 0
