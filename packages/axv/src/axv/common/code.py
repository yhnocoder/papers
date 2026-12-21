import subprocess
from pathlib import Path
from typing import Any

import axv

PACKAGE = Path(axv.__file__).parent
GIT_SECONDS = 30


def git(folder: Path, *arguments: str) -> str | None:
    try:
        done = subprocess.run(["git", "-C", str(folder), *arguments], capture_output=True, text=True, timeout=GIT_SECONDS, check=False)  # noqa: S603, S607
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def code_of(folder: Path) -> dict[str, Any] | None:
    commit = git(folder, "rev-parse", "HEAD")
    changes = git(folder, "status", "--porcelain", "--", ".")
    if commit is None or changes is None:
        return None
    return {"commit": commit.strip(), "dirty": bool(changes.strip())}


def this_code() -> dict[str, Any] | None:
    return code_of(PACKAGE)
