import argparse
import importlib
import importlib.util
import json
import os
import sys
import time
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

from axv import web
from axv.environment import Environment
from axv.errors import AxvError

EXIT_FAILED = 1
CATALOG = "catalog"
CATALOG_PACKAGES = ("pyarrow", "duckdb")


def entry() -> None:
    try:
        code = main(sys.argv[1:], real_environment())
        sys.stdout.flush()
    except BrokenPipeError:
        discard_remaining_output()
        code = EXIT_FAILED
    sys.exit(code)


def real_environment() -> Environment:
    return Environment(os.environ, Path.cwd(), Path.home(), lambda: datetime.now(UTC), sys.stdout, sys.stderr, web.fetch, time.sleep)


def discard_remaining_output() -> None:
    os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


def main(arguments: Sequence[str], environment: Environment) -> int:
    try:
        options = parser(arguments).parse_args(arguments)
        return options.run(options, environment)
    except BrokenPipeError:
        raise
    except (AxvError, OSError, json.JSONDecodeError) as error:
        environment.stderr.write(f"axv: {error}\n")
        return EXIT_FAILED


def parser(arguments: Sequence[str]) -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="axv", description="Work with arXiv: a catalog of paper metadata, and the full text of single papers.")
    commands = root.add_subparsers(dest="command", required=True, metavar="COMMAND")
    catalog = commands.add_parser(CATALOG, help="the catalog of paper metadata")
    if arguments[:1] == [CATALOG]:
        configure_catalog(catalog)
    return root


def configure_catalog(catalog: argparse.ArgumentParser) -> None:
    if any(importlib.util.find_spec(package) is None for package in CATALOG_PACKAGES):
        raise AxvError('the catalog commands need more packages; install axv with its "catalog" extra, written axv[catalog]')
    importlib.import_module("axv.catalog.commands").configure(catalog)
