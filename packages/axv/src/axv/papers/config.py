from pathlib import Path

from axv.config import local_folder
from axv.environment import Environment

PART = "papers"


def cache_folder(named: Path | None, config: Path | None, environment: Environment) -> Path:
    return local_folder(PART, Path(PART), named, config, environment)
