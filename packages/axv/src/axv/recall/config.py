import math
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from axv.config import ConfigError, configured_folder, nearest_config, settings_of
from axv.environment import Environment
from axv.recall.skill import ABSTRACT, FEATURED, MAIN_TEXT, STEPS, instructions_key, packaged_instructions, packaged_taste, skills_of

PART = "recall"
CONCURRENCY = 4
MODEL = "sonnet"
FEATURED_MODEL = "opus"
QUIET_AFTER = 300
TIMEOUTS = {ABSTRACT: 900, MAIN_TEXT: 1800, FEATURED: 3600}
SIZES: Mapping[str, Mapping[str, int]] = {ABSTRACT: {"chunk_size": 100, "page_size": 20}, MAIN_TEXT: {"chunk_size": 7, "chunk_chars": 420_000}, FEATURED: {}}
OWN_MODEL = (FEATURED,)


@dataclass(frozen=True, slots=True)
class StepSettings:
    instructions: Mapping[str, Path]
    timeout: float
    sizes: Mapping[str, int]
    model: str


@dataclass(frozen=True, slots=True)
class RecallSettings:
    folder: Path
    taste: Path
    model: str
    concurrency: int
    quiet_after: float
    steps: Mapping[str, StepSettings]


def read_settings(config: Path | None, environment: Environment) -> RecallSettings:
    found = nearest_config(config, environment)
    if found is None:
        defaults = {step: step_settings(Path(), step, None, MODEL) for step in STEPS}
        return RecallSettings(environment.cache / PART, packaged_taste(), MODEL, CONCURRENCY, QUIET_AFTER, defaults)
    held = section(found, settings_of(found, PART), PART)
    model = model_of(found, held, MODEL, PART)
    return RecallSettings(
        folder=configured_folder(found, PART) or environment.cache / PART,
        taste=file_of(found, held, "taste", PART) or packaged_taste(),
        model=model,
        concurrency=whole_number(found, held, "concurrency", CONCURRENCY, PART),
        quiet_after=seconds_of(found, held, "quiet_after", QUIET_AFTER, PART),
        steps={step: step_settings(found, step, held.get(step), model) for step in STEPS},
    )


def step_settings(path: Path, step: str, settings: object, model: str) -> StepSettings:
    where = f"{PART}.{step}"
    held = section(path, settings, where)
    keys = {instructions_key(step, skill): skill for skill in skills_of(step)}
    return StepSettings(
        instructions={key: file_of(path, held, key, where) or packaged_instructions(step, skill) for key, skill in keys.items()},
        timeout=seconds_of(path, held, "timeout", TIMEOUTS[step], where),
        sizes={name: whole_number(path, held, name, default, where) for name, default in SIZES[step].items()},
        model=model_of(path, held, FEATURED_MODEL, where) if step in OWN_MODEL else model,
    )


def section(path: Path, settings: object, where: str) -> Mapping[str, Any]:
    if settings is None:
        return {}
    if not isinstance(settings, Mapping):
        raise ConfigError(f"{path}: [{where}] must be a section")
    return cast("Mapping[str, Any]", settings)


def file_of(path: Path, settings: Mapping[str, Any], name: str, where: str) -> Path | None:
    named: object = settings.get(name)
    if named is None:
        return None
    if not isinstance(named, str) or not named.strip():
        raise ConfigError(f"{path}: [{where}] {name} must be the path of a file")
    return path.parent / Path(named).expanduser()


def whole_number(path: Path, settings: Mapping[str, Any], name: str, default: int, where: str) -> int:
    number: object = settings.get(name, default)
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ConfigError(f"{path}: [{where}] {name} must be a whole number of at least 1")
    return number


def model_of(path: Path, settings: Mapping[str, Any], default: str, where: str) -> str:
    model: object = settings.get("model", default)
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"{path}: [{where}] model must name a model, as agentrun takes it")
    return model.strip()


def seconds_of(path: Path, settings: Mapping[str, Any], name: str, default: int, where: str) -> float:
    seconds: object = settings.get(name, default)
    if isinstance(seconds, bool) or not isinstance(seconds, int | float) or not math.isfinite(seconds) or seconds <= 0:
        raise ConfigError(f"{path}: [{where}] {name} must be a positive number of seconds")
    return float(seconds)
