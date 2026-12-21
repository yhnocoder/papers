import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from axv.common.buckets import SECTION, Remote, buckets_in, remote_for
from axv.common.config import ConfigError, configured_folder, expanded, nearest_config, settings_of
from axv.common.environment import Environment
from axv.pipeline.runtime.agents.skills import packaged_instructions, packaged_taste
from axv.pipeline.runtime.step import Flow, Step

PIPELINE = "pipeline"
CONCURRENCY = 4
QUIET_AFTER = 300
PIPELINE_KEYS = ("dir", "concurrency", "quiet_after", SECTION)
STAGE_KEYS = ("taste", "model")


@dataclass(frozen=True, slots=True)
class StepSettings:
    taste: Path
    model: str | None
    instructions: Mapping[str, Path]
    timeout: float
    sizes: Mapping[str, int]
    models: Mapping[str, str]
    files: Mapping[str, Path | None]


@dataclass(frozen=True, slots=True)
class Settings:
    folder: Path
    concurrency: int
    quiet_after: float
    steps: Mapping[str, StepSettings]
    remote: Remote | None = None


def read_settings(config: Path | None, environment: Environment, flow: Flow) -> Settings:
    steps = flow.steps
    found = nearest_config(config, environment)
    if found is None:
        defaults = {name: step_settings(Path(), step, {}, {}, environment) for name, step in steps.items()}
        return Settings(environment.cache, CONCURRENCY, QUIET_AFTER, defaults)
    held = section(found, settings_of(found, PIPELINE), PIPELINE)
    only_known(found, held, PIPELINE, PIPELINE_KEYS)
    for stage in flow.stages:
        stage_steps = [step for step in steps.values() if step.stage == stage]
        only_known(found, section(found, settings_of(found, stage), stage), stage, stage_keys(stage_steps))
        for step in stage_steps:
            if step.section != stage:
                only_known(found, section(found, nested(found, step.section), step.section), step.section, step_keys(step))
    return Settings(
        folder=configured_folder(found, PIPELINE, environment.home) or environment.cache,
        concurrency=whole_number(found, held, "concurrency", CONCURRENCY, PIPELINE),
        quiet_after=seconds_of(found, held, "quiet_after", QUIET_AFTER, PIPELINE),
        steps={name: step_settings(found, step, nested(found, step.stage), nested(found, step.section), environment) for name, step in steps.items()},
        remote=remote_for(buckets_in(found, environment.home), environment),
    )


def step_keys(step: Step) -> tuple[str, ...]:
    own = (*(skill.model_key for skill in step.own_models), *(each.name for each in step.files))
    return (*(skill.key for skill in step.skills), *own, "timeout", *(size.name for size in step.sizes))


def stage_keys(steps: Sequence[Step]) -> tuple[str, ...]:
    own = [key for step in steps if step.section == step.stage for key in step_keys(step)]
    inner = [step.name for step in steps if step.section != step.stage]
    wanted = {"taste": any(step.skills and step.has_taste for step in steps), "model": any(step.model is not None for step in steps)}
    shared = [key for key in STAGE_KEYS if wanted[key]]
    return (*shared, *own, *inner)


def only_known(path: Path, settings: Mapping[str, Any], where: str, known: Sequence[str]) -> None:
    if unknown := [name for name in settings if name not in known]:
        raise ConfigError(f"{path}: [{where}] has no setting {', '.join(unknown)}; its settings are {', '.join(known)}")


def nested(path: Path, where: str) -> object:
    part, *inner = where.split(".")
    held: object = settings_of(path, part)
    for name in inner:
        held = section(path, held, part).get(name)
    return held


def step_settings(path: Path, step: Step, stage_settings: object, step_section: object, environment: Environment) -> StepSettings:
    stage = section(path, stage_settings, step.stage)
    where = step.section
    held = section(path, step_section, where)
    return StepSettings(
        taste=file_of(path, stage, "taste", step.stage, environment.home) or packaged_taste(step.stage),
        model=None if step.model is None else model_of(path, stage, "model", step.model, step.stage),
        instructions={
            skill.key: file_of(path, held, skill.key, where, environment.home) or packaged_instructions(step.stage, skill.name) for skill in step.skills
        },
        timeout=seconds_of(path, held, "timeout", step.timeout, where),
        sizes={size.name: whole_number(path, held, size.name, size.default, where) for size in step.sizes},
        models={skill.name: model_of(path, held, skill.model_key, skill.model, where) for skill in step.skills if skill.model is not None},
        files={
            each.name: file_of(path, held, each.name, where, environment.home) or (environment.cache / each.cached if each.cached else None)
            for each in step.files
        },
    )


def section(path: Path, settings: object, where: str) -> Mapping[str, Any]:
    if settings is None:
        return {}
    if not isinstance(settings, Mapping):
        raise ConfigError(f"{path}: [{where}] must be a section")
    return cast("Mapping[str, Any]", settings)


def file_of(path: Path, settings: Mapping[str, Any], name: str, where: str, home: Path) -> Path | None:
    named: object = settings.get(name)
    if named is None:
        return None
    if not isinstance(named, str) or not named.strip():
        raise ConfigError(f"{path}: [{where}] {name} must be the path of a file")
    return path.parent / expanded(named, home)


def whole_number(path: Path, settings: Mapping[str, Any], name: str, default: int, where: str) -> int:
    number: object = settings.get(name, default)
    if isinstance(number, bool) or not isinstance(number, int) or number < 1:
        raise ConfigError(f"{path}: [{where}] {name} must be a whole number of at least 1")
    return number


def model_of(path: Path, settings: Mapping[str, Any], name: str, default: str, where: str) -> str:
    model: object = settings.get(name, default)
    if not isinstance(model, str) or not model.strip():
        raise ConfigError(f"{path}: [{where}] {name} must name a model, as agentrun takes it")
    return model.strip()


def seconds_of(path: Path, settings: Mapping[str, Any], name: str, default: int, where: str) -> float:
    seconds: object = settings.get(name, default)
    if isinstance(seconds, bool) or not isinstance(seconds, int | float) or not math.isfinite(seconds) or seconds <= 0:
        raise ConfigError(f"{path}: [{where}] {name} must be a positive number of seconds")
    return float(seconds)
