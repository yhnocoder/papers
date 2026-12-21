import io
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from support.boundary import unprepared

from axv.cli import main
from axv.common.environment import Environment
from axv.common.web import Reply

NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)
COMMITTED = {"commit": "c80f14ee0ea594493d9426a59e4c78db4ac1b369", "dirty": False}
COLORS = re.compile(r"\x1b\[[0-9;]*m")


class Site(Protocol):
    requests: list[str]
    allowed: dict[str, float]

    def fetch(self, url: str, seconds: float) -> Reply: ...


class Terminal(io.StringIO):
    def isatty(self):
        return True


def plain(shown):
    return COLORS.sub("", shown)


def plain_lines(shown):
    return [" ".join(line.split()) for line in plain(shown).splitlines()]


def no_fetch(url: str, _seconds: float) -> Reply:
    raise unprepared(f"{url} was requested in a test that prepared no answer for it")


def no_pause(_seconds: float) -> None:
    return None


def environment(  # noqa: PLR0913
    folder: Path, home: Path, *, site: Site | None = None, programs: Path | None = None, stdin: str = "", variables=None, **given
) -> Environment:
    variables = ({"PATH": str(programs)} if programs is not None else {}) | (variables or {})
    closed = {
        "variables": variables,
        "stdin": io.StringIO(stdin),
        "stdout": io.StringIO(),
        "stderr": io.StringIO(),
        "now": lambda: NOW,
        "pause": no_pause,
        "fetch": no_fetch if site is None else site.fetch,
        "code": lambda: COMMITTED,
    }
    return Environment(directory=folder, home=home, **closed | given)


@dataclass(frozen=True)
class Ran:
    code: int | str | None
    stdout: str
    stderr: str
    folder: Path
    home: Path
    requests: list[str] = field(default_factory=list)
    allowed: dict[str, float] = field(default_factory=dict)
    pauses: list[float] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)

    @property
    def lines(self):
        return [json.loads(line) for line in self.stdout.splitlines()]


def run(arguments: Sequence[str], folder: Path, home: Path, *, site: Site | None = None, stdout: io.StringIO | None = None, **given) -> Ran:
    shown, said, pauses = stdout or io.StringIO(), io.StringIO(), []
    given.setdefault("pause", pauses.append)
    try:
        code = main(list(arguments), environment(folder, home, site=site, stdout=shown, stderr=said, **given))
    except SystemExit as stopped:
        code = stopped.code
    requests, allowed = (site.requests, site.allowed) if site is not None else ([], {})
    return Ran(code, shown.getvalue(), said.getvalue(), folder, home, requests, allowed, pauses)


WITHOUT_OPTIONAL_PACKAGES = """
import sys
for name in ("bs4", "lxml", "markdownify", "pymupdf"):
    sys.modules[name] = None
from axv.cli import entry
sys.argv = ["axv", *sys.argv[1:]]
entry()
"""


def without_optional_packages(tmp_path, *arguments):
    command = [sys.executable, "-c", WITHOUT_OPTIONAL_PACKAGES, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp_path)  # noqa: S603
