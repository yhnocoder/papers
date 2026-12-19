import io
from datetime import UTC, datetime

from axv.common.environment import Environment
from axv.common.web import Reply

NOW = datetime(2026, 12, 14, 9, 30, tzinfo=UTC)


def no_fetch(url: str, _seconds: float) -> Reply:
    raise AssertionError(f"unexpected request for {url}")


def no_pause(_seconds: float) -> None:
    return None


def environment(directory, home, **given):
    untouched = {"variables": {}, "stdin": io.StringIO(), "stdout": io.StringIO(), "stderr": io.StringIO()}
    return Environment(directory=directory, home=home, **{**untouched, "now": lambda: NOW, "pause": no_pause, "fetch": no_fetch, **given})
