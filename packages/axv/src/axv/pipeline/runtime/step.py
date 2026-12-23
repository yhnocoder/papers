from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from rich.console import RenderableType

from axv.common.buckets import Remote
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.uploads import Context, Uploads
from axv.pipeline.runtime.asked import Asked
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.runs import Run
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.skills.checking import PAPERS

type Papers = list[dict[str, Any]]
MODEL_SUFFIX = "_model"


@dataclass(frozen=True, slots=True)
class Skill:
    name: str
    key: str
    help: str
    model: str | None = None

    @property
    def model_key(self) -> str:
        return f"{self.name}{MODEL_SUFFIX}"


@dataclass(frozen=True, slots=True)
class Size:
    name: str
    default: int | None
    help: str | None = None


@dataclass(frozen=True, slots=True)
class DataFile:
    name: str
    help: str
    cached: str | None = None


def fields(*names: str) -> Callable[[Mapping[str, Any]], dict[str, Any]]:
    def picked(paper: Mapping[str, Any]) -> dict[str, Any]:
        return {name: paper.get(name) for name in names}

    return picked


ID_AND_VERSION = fields("id", "version")


class NoUpstreamError(AxvError):
    pass


def no_upstream(step: "Step") -> Path:
    raise NoUpstreamError(f"{step.title} has no result to read here")


def no_current(_step: "Step") -> Path | None:
    return None


@dataclass(frozen=True, slots=True)
class Given:
    asked: Asked
    config: Path | None
    environment: Environment
    upstream: Callable[["Step"], Path] = no_upstream
    current: Callable[["Step"], Path | None] = no_current
    tier: str | None = None
    taken_from: Mapping[str, Path] = field(default_factory=dict[str, Path])


@dataclass(frozen=True, slots=True)
class Taken:
    papers: Papers
    withdrawn: Sequence[Mapping[str, Any]] | None = None
    taken_from: Mapping[str, Path] = field(default_factory=dict[str, Path])


@dataclass(frozen=True, slots=True, kw_only=True)
class Step:
    name: str
    title: str
    stage: str
    skills: Sequence[Skill]
    sizes: Sequence[Size]
    timeout: int
    model: str | None
    source: "Step | None"
    expected: Sequence[str]
    preparing: str
    counts: frozenset[str]
    take: Callable[[Given], Taken]
    entering: Callable[[Run], Papers] | None
    prepare: Callable[[Run, Papers, Mapping[str, Any], Given], None]
    sum_up: Callable[[Run, Sequence[Mapping[str, Any]], Sequence[Mapping[str, Any]]], dict[str, Any]]
    outcomes: Callable[[Run, bool], dict[str, Outcome]]
    shown: Callable[[Mapping[str, Any], Path], list[RenderableType]]
    ended: Callable[[Mapping[str, Any], int], str | None]
    inputs: Callable[[Mapping[str, Any]], dict[str, Any]] = ID_AND_VERSION
    digests: Callable[[Run], dict[str, dict[str, str]]] | None = None
    files: Sequence[DataFile] = ()
    subagents: bool = False
    has_taste: bool = True
    results: Sequence[str] = (PAPERS, JUDGMENTS)
    process: Sequence[str] = ()
    cleared: Mapping[str, Sequence[str]] = field(default_factory=dict[str, Sequence[str]])
    judged: str = JUDGMENTS
    carry: Callable[[Run, Run, Sequence[str]], None] | None = None
    uploads: Callable[[Path, Remote, Context], Uploads] | None = None
    sources: Callable[[Path], Mapping[str, str | None]] | None = None

    @property
    def own_models(self) -> list[Skill]:
        return [skill for skill in self.skills if skill.model is not None]

    @property
    def path_names(self) -> tuple[str, ...]:
        return tuple(each.name for each in self.files)

    @property
    def section(self) -> str:
        return self.stage if self.name == self.stage else f"{self.stage}.{self.name}"


class UnknownStepError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Flow:
    commands: Mapping[str, Sequence[Step]]

    @property
    def steps(self) -> dict[str, Step]:
        return {step.name: step for steps in self.commands.values() for step in steps}

    @property
    def expected(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(value for step in self.steps.values() for value in step.expected))

    @property
    def stages(self) -> tuple[str, ...]:
        return tuple(dict.fromkeys(step.stage for step in self.steps.values()))

    def step_named(self, name: str) -> Step:
        steps = self.steps
        if name not in steps:
            raise UnknownStepError(f"{name} is not a step this axv knows; the steps are {', '.join(steps)}")
        return steps[name]

    def maker_of(self, step: Step) -> str:
        return next(f"axv {command}" for command, steps in self.commands.items() if step in steps)
