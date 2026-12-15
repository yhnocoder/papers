import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from axv.config import ConfigError, configured_folder, nearest_config, settings_of
from axv.environment import Environment
from axv.recall.skill import packaged_guideline

PART = "recall"
CONCURRENCY = 4
TIMEOUT = 900
MODEL = "sonnet"
CHUNK_SIZE = 100
PAGE_SIZE = 20


@dataclass(frozen=True, slots=True)
class RecallSettings:
    guideline: Path
    folder: Path
    concurrency: int
    timeout: float
    model: str
    chunk_size: int
    page_size: int


def read_settings(config: Path | None, environment: Environment) -> RecallSettings:
    found = nearest_config(config, environment)
    if found is None:
        return RecallSettings(packaged_guideline(), environment.cache / PART, CONCURRENCY, TIMEOUT, MODEL, CHUNK_SIZE, PAGE_SIZE)
    settings = cast("object", settings_of(found, PART) or {})
    if not isinstance(settings, Mapping):
        raise ConfigError(f"{found}: [{PART}] must be a section")
    held = cast("Mapping[str, Any]", settings)
    return RecallSettings(
        guideline=guideline_of(found, held),
        folder=configured_folder(found, PART) or environment.cache / PART,
        concurrency=whole_number(found, held, "concurrency", CONCURRENCY),
        timeout=timeout_of(found, held),
        model=model_of(found, held),
        chunk_size=whole_number(found, held, "chunk_size", CHUNK_SIZE),
        page_size=whole_number(found, held, "page_size", PAGE_SIZE),
    )


def guideline_of(path: Path, settings: Mapping[str, Any]) -> Path:
    guideline: object = settings.get("guideline")
    if guideline is None:
        return packaged_guideline()
    if not isinstance(guideline, str) or not guideline.strip():
        raise ConfigError(f"{path}: [{PART}] guideline must be the path of a guideline file")
    return path.parent / Path(guideline).expanduser()


def whole_number(path: Path, settings: Mapping[str, Any], name: str, default: int) -> int:
    number: object = settings.get(name, default)
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ConfigError(f"{path}: [{PART}] {name} must be a whole number of at least 1")
    return number


def model_of(path: Path, settings: Mapping[str, Any]) -> str:
    model: object = settings.get("model", MODEL)
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"{path}: [{PART}] model must name a model, as agentrun takes it")
    return model.strip()


def timeout_of(path: Path, settings: Mapping[str, Any]) -> float:
    timeout: object = settings.get("timeout", TIMEOUT)
    if isinstance(timeout, bool) or not isinstance(timeout, int | float) or not math.isfinite(timeout) or timeout <= 0:
        raise ConfigError(f"{path}: [{PART}] timeout must be a positive number of seconds")
    return float(timeout)
