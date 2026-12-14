from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import TextIO


@dataclass(frozen=True, slots=True)
class Environment:
    variables: Mapping[str, str]
    directory: Path
    home: Path
    now: Callable[[], datetime]
    stdout: TextIO
    stderr: TextIO
    fetch: Callable[[str], bytes]
    pause: Callable[[float], None]
