import argparse
import textwrap
from functools import partial
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.live import Live

from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.common.help import DescribedHelpFormatter
from axv.common.output import write_result
from axv.pipeline.runtime.agents.lock import holder
from axv.pipeline.runtime.asked import DAY, day_of
from axv.pipeline.runtime.config import Settings, read_settings
from axv.pipeline.runtime.phrases import listed
from axv.pipeline.runtime.status.day import day_status, day_view
from axv.pipeline.runtime.status.panel import run_panel, runs_table
from axv.pipeline.runtime.status.state import Found, found_runs, last_ended, named_run, run_status, written_summary
from axv.pipeline.runtime.status.view import readable
from axv.pipeline.runtime.step import Flow

EXIT_USAGE = 2
WATCH_SECONDS = 1.0
DESCRIPTION_WIDTH = 79
DESCRIPTION = (
    (
        "Show how a day goes, how one run goes, or the runs of {stages} at work. A run is at work while an axv holds its lock,"
        " so a run whose axv was killed is not shown as at work."
    ),
    "Everything shown is read from the folders of the runs, so it works from any terminal or session on the machine that runs them.",
)
EPILOG = """\
without DATE or RUN:
  each run at work on a line: its papers, its step, its chunks, how long it
  has run and what it has cost. With no run at work, the last to end.

with DATE:
  each step of the day: whether its current result is done, a run of it is
  at work, or its last run stopped before it finished; which run holds the
  current result; and whether that result is published, as far as this
  machine knows: it published the result, or pulled it from the bucket.

with RUN:
  a run at work shows each step with its chunks, each agent at work with its
  attempt, how long it has worked, how long since its last event and the last
  tool it called, and the cost so far. An agent with no event for quiet_after
  seconds in [pipeline] of the config (300 without it) is marked quiet. A run
  that has ended shows its summary, as the run printed it; a run whose axv
  ended before it summed up shows where it stopped.

  RUN is STAGE/LABEL/RUN, as a run prints when it starts, LABEL/RUN, RUN
  alone when no other run has that name, or the folder of the run.

  On a terminal it is drawn for people; otherwise it is a line of JSON.

--watch:
  redraws the run every second until it ends, then shows its summary. Ctrl-C
  stops watching; the run goes on. Not on a terminal, it waits for the run to
  end and prints the summary as JSON.
"""


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    parser = commands.add_parser(
        "status",
        help="show how a day or a run goes, or the runs at work",
        description=description(flow),
        epilog=EPILOG,
        formatter_class=DescribedHelpFormatter,
    )
    parser.add_argument(
        "run_name",
        nargs="?",
        metavar="DATE | RUN",
        help=f"a day, written YYYY-MM-DD; or a run, such as {flow.stages[-1]}/date-2026-12-11/20261218T192248Z or its folder",
    )
    parser.add_argument("--watch", action="store_true", help="follow the run until it ends")
    parser.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    parser.set_defaults(run=partial(show_status, flow))


def description(flow: Flow) -> str:
    stages = listed(list(flow.stages), "and")
    return "\n".join(textwrap.fill(paragraph.format(stages=stages), DESCRIPTION_WIDTH) for paragraph in DESCRIPTION)


def show_status(flow: Flow, options: argparse.Namespace, environment: Environment) -> int:
    settings = read_settings(options.config, environment, flow)
    if options.run_name is None:
        if options.watch:
            environment.stderr.write("axv: --watch follows one run; name it, as axv status lists them\n")
            return EXIT_USAGE
        write_result(environment.stdout, listing(flow, settings, environment), partial(runs_table, flow))
        return 0
    if DAY.fullmatch(options.run_name):
        if options.watch:
            environment.stderr.write("axv: --watch follows one run; name it, as axv status DATE lists them\n")
            return EXIT_USAGE
        date = day_of(options.run_name).isoformat()
        write_result(environment.stdout, day_status(flow, settings.folder, date), partial(day_view, flow))
        return 0
    found = named_run(settings.folder, flow.stages, options.run_name, environment.directory)
    if options.watch:
        return watch(flow, found, settings, environment)
    show(flow, found, settings, environment)
    return 0


def listing(flow: Flow, settings: Settings, environment: Environment) -> dict[str, Any]:
    runs = found_runs(settings.folder, flow.stages)
    held = {each.run.full_name: holder(each.run) is not None for each in runs}
    running = [run_status(each, environment.now(), settings.quiet_after) for each in runs if held[each.run.full_name]]
    ended = [each for each in runs if not held[each.run.full_name]]
    return {"running": [each for each in running if each["running"]], "last_ended": last_ended(ended)}


def status_of(found: Found, settings: Settings, environment: Environment) -> dict[str, Any]:
    return run_status(found, environment.now(), settings.quiet_after)


def show(flow: Flow, found: Found, settings: Settings, environment: Environment) -> None:
    status = status_of(found, settings, environment)
    if not status["running"] and (summary := written_summary(found)) is not None:
        write_result(environment.stdout, summary, partial(readable, flow, found.run.folder))
        return
    write_result(environment.stdout, status, partial(run_panel, flow, watching=False))


def watch(flow: Flow, found: Found, settings: Settings, environment: Environment) -> int:
    console = Console(file=environment.stdout)
    status = status_of(found, settings, environment)
    if not console.is_terminal:
        while status["running"]:
            environment.pause(WATCH_SECONDS)
            status = status_of(found, settings, environment)
    elif status["running"]:
        try:
            with Live(run_panel(flow, status, watching=True), console=console, transient=True, refresh_per_second=4) as live:
                while status["running"]:
                    environment.pause(WATCH_SECONDS)
                    status = status_of(found, settings, environment)
                    live.update(run_panel(flow, status, watching=True))
        except KeyboardInterrupt:
            environment.stderr.write(f"Stopped watching; run {status['name']} goes on\n")
            return 0
    show(flow, found, settings, environment)
    return 0
