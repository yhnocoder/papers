from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO

from axv.common.web import Reply


@dataclass(frozen=True, slots=True, kw_only=True)
class Environment:
    variables: Mapping[str, str]
    directory: Path
    home: Path
    stdin: TextIO
    stdout: TextIO
    stderr: TextIO
    now: Callable[[], datetime]
    pause: Callable[[float], None]
    get: Callable[[str], Reply]

    @property
    def cache(self) -> Path:
        return self.home / ".cache" / "axv"
