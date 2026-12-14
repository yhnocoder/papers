import math
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from axv.config import ConfigError, local_folder, nearest_config, settings_of
from axv.environment import Environment
from axv.pacing import HORIZON
from axv.sites import ARXIV_SITE, Site

PART = "papers"


def cache_folder(named: Path | None, config: Path | None, environment: Environment) -> Path:
    return local_folder(PART, Path(PART), named, config, environment)


def arxiv_site(config: Path | None, environment: Environment) -> Site:
    found = nearest_config(config, environment)
    interval = None if found is None else configured_interval(found)
    return ARXIV_SITE if interval is None else replace(ARXIV_SITE, interval=interval)


def configured_interval(path: Path) -> float | None:
    settings = settings_of(path, PART)
    interval: object = settings.get("interval") if isinstance(settings, Mapping) else None
    if interval is None:
        return None
    if isinstance(interval, bool) or not isinstance(interval, int | float) or not math.isfinite(interval) or not 0 <= interval <= HORIZON:
        raise ConfigError(f"{path}: [{PART}] interval must be a number of seconds from 0 to {HORIZON:g}")
    return float(interval)
