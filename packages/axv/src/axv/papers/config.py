from pathlib import Path

from axv.common.config import local_folder
from axv.common.environment import Environment

PART = "papers"


def cache_folder(named: Path | None, config: Path | None, environment: Environment) -> Path:
    return local_folder(PART, Path(PART), named, config, environment)
