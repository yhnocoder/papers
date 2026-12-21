import argparse
import json
import os
import sys
import time
from collections.abc import Iterable, Sequence
from contextlib import redirect_stdout
from datetime import UTC, datetime
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any, cast

from axv.catalog import commands as catalog
from axv.common import web
from axv.common.code import this_code
from axv.common.environment import Environment
from axv.common.errors import AxvError, UsageError
from axv.common.exits import EXIT_CODES_HELP, FAILED, USAGE
from axv.common.help import DescribedHelpFormatter, HelpFormatter, grouped
from axv.papers import commands as papers
from axv.pipeline import publish
from axv.pipeline.compose import commands as compose
from axv.pipeline.curate import commands as curate
from axv.pipeline.flow import FLOW
from axv.pipeline.reading import commands as reading
from axv.pipeline.recall import commands as recall
from axv.pipeline.runtime.status import command as status_command
from axv.pipeline.translate import commands as translate

if TYPE_CHECKING:
    from _typeshed import SupportsWrite

DESCRIPTION = """\
axv makes a daily edition of new arXiv papers: it takes a day's batch from the
catalog, sorts the papers with agents, writes notes on the best of them,
translates the Featured ones, and puts the edition together.

DATE is the day arXiv lists the batch under, written YYYY-MM-DD: the morning it
comes out in Beijing. There is a batch on weekdays only.
Most stages take DATE for the whole batch, DATE and paper ids for some papers of
it, or paper ids alone to try papers outside any day."""
GROUPS = (
    ("before a day: the catalog (harvested daily on a schedule)", ("catalog",)),
    ("the stages of a day, in order", ("recall", "curate", "reading", "translate", "compose")),
    ("follow and publish", ("status", "publish")),
    ("full text of papers (outside the stages)", ("paper",)),
)
ORDER = {"recall": "1", "curate": "2", "reading": "3", "translate": "3", "compose": "4"}
EXAMPLES = f"""\
examples:
  axv catalog status                         how far the catalog reaches
  axv recall 2026-12-11 --publish            sort the papers of a day and publish the result
  axv status 2026-12-11                      how far the day has gone
  axv reading 2026-12-11 2612.16829          write the note of one paper again
  axv compose 2026-12-11                     put the edition together again
  axv reading 2612.16829 --as featured       try a note on a paper outside any day

{EXIT_CODES_HELP}"""


def entry() -> None:
    try:
        code = main(sys.argv[1:], real_environment())
        sys.stdout.flush()
    except BrokenPipeError:
        discard_remaining_output()
        code = FAILED
    sys.exit(code)


def real_environment() -> Environment:
    return Environment(
        variables=os.environ,
        directory=Path.cwd(),
        home=Path.home(),
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
        now=lambda: datetime.now(UTC),
        pause=time.sleep,
        fetch=web.Connections().get,
        code=this_code,
    )


def discard_remaining_output() -> None:
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(arguments: Sequence[str], environment: Environment) -> int:
    try:
        options = parser().parse_args(arguments)
        return options.run(options, environment)
    except BrokenPipeError:
        raise
    except UsageError as error:
        environment.stderr.write(f"axv: {error}\n")
        return USAGE
    except (AxvError, OSError, json.JSONDecodeError) as error:
        environment.stderr.write(f"axv: {error}\n")
        return FAILED
    except KeyboardInterrupt:
        environment.stderr.write("axv: interrupted\n")
        return FAILED


class Parser(argparse.ArgumentParser):
    def __init__(self, *arguments: Any, **options: Any) -> None:  # noqa: ANN401
        super().__init__(*arguments, **{"formatter_class": HelpFormatter, **options})

    def add_subparsers(self, **options: Any) -> Any:  # noqa: ANN401
        self.set_defaults(run=self.unasked)
        options.setdefault("parser_class", Nested)
        return super().add_subparsers(**options)

    def unasked(self, _options: argparse.Namespace, environment: Environment) -> int:
        self.print_help(environment.stderr)
        return USAGE

    def print_help(self, file: "SupportsWrite[str] | None" = None) -> None:
        with redirect_stdout(cast("IO[str]", file or sys.stdout)):
            super().print_help(file)

    def print_usage(self, file: "SupportsWrite[str] | None" = None) -> None:
        with redirect_stdout(cast("IO[str]", file or sys.stdout)):
            super().print_usage(file)


class Nested(Parser):
    def parse_known_args(self, args: Iterable[str] | None = None, namespace: argparse.Namespace | None = None) -> tuple[argparse.Namespace, list[str]]:  # type: ignore[override]
        known, extras = super().parse_known_args(args, namespace or argparse.Namespace())
        if extras:
            self.error(f"unrecognized arguments: {' '.join(extras)}")
        return known, extras


def parser() -> argparse.ArgumentParser:
    root = Parser(prog="axv", usage="%(prog)s COMMAND ...", description=DESCRIPTION, epilog=EXAMPLES, formatter_class=DescribedHelpFormatter)
    commands = root.add_subparsers(dest="command", metavar="COMMAND", prog="axv")
    catalog.configure(commands)
    recall.configure(commands, FLOW)
    curate.configure(commands, FLOW)
    reading.configure(commands, FLOW)
    translate.configure(commands, FLOW)
    compose.configure(commands, FLOW)
    status_command.configure(commands, FLOW)
    publish.configure(commands, FLOW)
    papers.configure(commands)
    grouped(root, commands, GROUPS, ORDER)
    return root
