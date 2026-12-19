import argparse
import json
import os
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from axv.catalog import commands as catalog
from axv.common import web
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.papers import commands as papers
from axv.pipeline.compose import commands as compose
from axv.pipeline.curate import commands as curate
from axv.pipeline.flow import FLOW
from axv.pipeline.reading import commands as reading
from axv.pipeline.recall import commands as recall
from axv.pipeline.runtime.status import command as status_command
from axv.pipeline.translate import commands as translate

EXIT_FAILED = 1
EXIT_INTERRUPTED = 130


def entry() -> None:
    try:
        code = main(sys.argv[1:], real_environment())
        sys.stdout.flush()
    except BrokenPipeError:
        discard_remaining_output()
        code = EXIT_FAILED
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
    )


def discard_remaining_output() -> None:
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(arguments: Sequence[str], environment: Environment) -> int:
    try:
        options = parser().parse_args(arguments)
        return options.run(options, environment)
    except BrokenPipeError:
        raise
    except (AxvError, OSError, json.JSONDecodeError) as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_FAILED
    except KeyboardInterrupt:
        environment.stderr.write("axv: interrupted\n")
        return EXIT_INTERRUPTED


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="axv", description="Work with arXiv: a catalog of paper metadata, the full text of single papers, and agents that sort the papers of a day."
    )
    commands = root.add_subparsers(dest="command", required=True, metavar="COMMAND")
    catalog.configure(commands)
    papers.configure(commands)
    recall.configure(commands, FLOW)
    curate.configure(commands, FLOW)
    reading.configure(commands, FLOW)
    translate.configure(commands, FLOW)
    compose.configure(commands, FLOW)
    status_command.configure(commands, FLOW)
    return root
