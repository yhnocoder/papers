import os
import sys
from pathlib import Path
from typing import Annotated
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

import duckdb
import httpx
import typer
from botocore.exceptions import BotoCoreError, ClientError
from rich.text import Text

from . import display
from .catalog.cli import commands as catalog
from .papers.cli import commands as papers
from .publishing.cli import commands as magazine

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Read and select arXiv papers.")
app.add_typer(catalog, name="catalog")
app.add_typer(papers, name="papers")
app.add_typer(magazine, name="magazine")


@app.callback()
def configure(
    config: Annotated[Path | None, typer.Option("--config", help="Path to axv.toml.")] = None,
    offline: Annotated[bool, typer.Option("--offline", help="Use local files only.")] = False,
):
    if config is not None:
        os.environ["AXV2_CONFIG"] = str(config)
    if offline:
        os.environ["AXV2_OFFLINE"] = "1"


def main() -> int:
    try:
        app()
    except BrokenPipeError:
        sys.stdout.close()
        return 0
    except (
        OSError,
        LookupError,
        RuntimeError,
        ValueError,
        ParseError,
        BadZipFile,
        duckdb.Error,
        httpx.HTTPError,
        ClientError,
        BotoCoreError,
    ) as error:
        display.errors.print(Text.assemble(("✗ axv2  ", "bold red"), str(error)))
        return 1
    return 0
