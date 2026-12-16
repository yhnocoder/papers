import argparse
from functools import partial
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.live import Live

from axv.config import VARIABLE
from axv.environment import Environment
from axv.output import write_result
from axv.recall.config import RecallSettings, read_settings
from axv.recall.lock import holder
from axv.recall.panel import run_panel, runs_table
from axv.recall.status import Found, found_runs, last_ended, named_run, run_status, summed_up
from axv.recall.view import readable

EXIT_USAGE = 2
WATCH_SECONDS = 1.0
DESCRIPTION = """\
Show the runs of axv recall and axv curate at work, or how one run goes. A run
is at work while an axv holds its lock, so a run whose axv was killed is not
shown as at work.
Everything shown is read from the folders of the run, so it works from any
terminal or session on the machine that runs it."""
EPILOG = """\
without RUN:
  each run at work on a line: its papers, its step, its chunks, how long it
  has run and what it has cost. With no run at work, the last to end.

with RUN:
  a run at work shows each step with its chunks, each agent at work with its
  attempt, how long it has worked, how long since its last event and the last
  tool it called, and the cost so far. An agent with no event for quiet_after
  seconds in [recall] of the config (300 without it) is marked quiet. A run
  that has ended shows its summary, as the run printed it; a run whose axv
  ended before it summed up shows where it stopped.

  On a terminal it is drawn for people; otherwise it is a line of JSON.

--watch:
  redraws the run every second until it ends, then shows its summary. Ctrl-C
  stops watching; the run goes on. Not on a terminal, it waits for the run to
  end and prints the summary as JSON.
"""


def configure(steps: Any) -> None:  # noqa: ANN401
    parser = steps.add_parser(
        "status",
        help="show the runs at work, or how one run goes",
        description=DESCRIPTION,
        epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    parser.add_argument(
        "run_name",
        nargs="?",
        metavar="RUN",
        help="the run, as LABEL/RUN, such as date-2026-06-04/20261215T052920Z, or RUN alone when no other run has that name",
    )
    parser.add_argument("--watch", action="store_true", help="follow the run until it ends")
    parser.set_defaults(run=show_status)


def show_status(options: argparse.Namespace, environment: Environment) -> int:
    settings = read_settings(options.config, environment)
    if options.run_name is None:
        if options.watch:
            environment.stderr.write("axv: --watch follows one run; name it, as axv recall status lists them\n")
            return EXIT_USAGE
        write_result(environment.stdout, listing(settings, environment), runs_table)
        return 0
    found = named_run(settings.folder, options.run_name)
    if options.watch:
        return watch(found, settings, environment)
    show(found, settings, environment)
    return 0


def listing(settings: RecallSettings, environment: Environment) -> dict[str, Any]:
    runs = found_runs(settings.folder)
    held = {each.run.name: holder(each.run) is not None for each in runs}
    running = [run_status(each, environment.now(), settings.quiet_after) for each in runs if held[each.run.name]]
    ended = [each for each in runs if not held[each.run.name]]
    return {"running": [each for each in running if each["running"]], "last_ended": last_ended(ended)}


def status_of(found: Found, settings: RecallSettings, environment: Environment) -> dict[str, Any]:
    return run_status(found, environment.now(), settings.quiet_after)


def show(found: Found, settings: RecallSettings, environment: Environment) -> None:
    status = status_of(found, settings, environment)
    if not status["running"] and (summary := summed_up(found)) is not None:
        write_result(environment.stdout, summary, readable)
        return
    write_result(environment.stdout, status, partial(run_panel, watching=False))


def watch(found: Found, settings: RecallSettings, environment: Environment) -> int:
    console = Console(file=environment.stdout)
    status = status_of(found, settings, environment)
    if not console.is_terminal:
        while status["running"]:
            environment.pause(WATCH_SECONDS)
            status = status_of(found, settings, environment)
    elif status["running"]:
        try:
            with Live(run_panel(status, watching=True), console=console, transient=True, refresh_per_second=4) as live:
                while status["running"]:
                    environment.pause(WATCH_SECONDS)
                    status = status_of(found, settings, environment)
                    live.update(run_panel(status, watching=True))
        except KeyboardInterrupt:
            environment.stderr.write(f"Stopped watching; run {status['name']} goes on\n")
            return 0
    show(found, settings, environment)
    return 0
