from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

from axv.web import Reply


@dataclass(frozen=True, slots=True)
class Environment:
    variables: Mapping[str, str]
    directory: Path
    home: Path
    now: Callable[[], datetime]
    stdout: TextIO
    stderr: TextIO
    get: Callable[[str], Reply]
    pause: Callable[[float], None]

    @property
    def cache(self) -> Path:
        return self.home / ".cache" / "axv"
