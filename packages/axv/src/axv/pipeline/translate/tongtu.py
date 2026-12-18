import json
import math
import shutil
import subprocess
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from axv.common.errors import AxvError
from axv.pipeline.runtime.agents.history import USAGE_FIELDS
from axv.pipeline.runtime.phrases import one_line

TONGTU = "tongtu"
TONGTU_SOURCE = "https://github.com/yhnocoder/tongtu"
OK = "ok"
FAILED = "failed"
FETCH = "fetch"
PDF_ROUTE = "pdf"
PDF_ONLY = "arXiv holds only a PDF of it and no LaTeX source, and only papers with a LaTeX source are translated"


class TongtuError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Stage:
    name: str
    status: str
    message: str
    manifest: Path | None

    @property
    def failure(self) -> str:
        return f"tongtu {self.name} ended as {self.status}" + (f": {self.message}" if self.message else "")


@dataclass(frozen=True, slots=True)
class Snapshot:
    state: str
    stage: str | None
    stages: Sequence[Stage]
    pdf: Path | None
    pages: int | None
    mode: str | None

    def named(self, name: str) -> Stage:
        return next(stage for stage in self.stages if stage.name == name)


@dataclass(frozen=True, slots=True)
class Verdict:
    translated: bool
    reason: str | None


def find_tongtu(variables: Mapping[str, str]) -> str | None:
    return shutil.which(TONGTU, path=variables.get("PATH"))


def fetch_command(executable: str, paper: str, workdir: Path) -> list[str]:
    return [executable, "stage", FETCH, paper, "--workdir", str(workdir)]


def run_command(executable: str, paper: str, workdir: Path, agent_timeout: float) -> list[str]:
    return [executable, "run", paper, "--workdir", str(workdir), "--agent-timeout", str(math.ceil(agent_timeout))]


def snapshot_of(executable: str, paper: str, workdir: Path) -> Snapshot:
    finished = subprocess.run([executable, "status", paper, "--workdir", str(workdir), "--json"], capture_output=True, text=True, check=False)  # noqa: S603
    said = one_line(finished.stderr or finished.stdout)
    if finished.returncode != 0:
        raise TongtuError(f"tongtu status exited with {finished.returncode}: {said}")
    try:
        found = cast("dict[str, Any]", json.loads(finished.stdout))
    except ValueError:
        raise TongtuError(f"tongtu status printed no JSON: {said}") from None
    stages = [
        Stage(stage["name"], stage["status"], stage["message"], Path(stage["manifest"]) if stage["manifest"] else None)
        for stage in cast("list[dict[str, Any]]", found["stages"])
    ]
    pdf = Path(found["pdf"]) if found["pdf"] else None
    return Snapshot(found["state"], found["stage"], stages, pdf, found["pages"], found["mode"])


def fetched(snapshot: Snapshot) -> Verdict | None:
    stage = snapshot.named(FETCH)
    if stage.status != OK:
        return Verdict(translated=False, reason=stage.failure)
    if stage.manifest is not None and json.loads(stage.manifest.read_text(encoding="utf-8")).get("route") == PDF_ROUTE:
        return Verdict(translated=False, reason=PDF_ONLY)
    return None


def ran(snapshot: Snapshot, code: int, said: str) -> Verdict:
    if snapshot.state == OK and snapshot.pdf is not None:
        return Verdict(translated=True, reason=None)
    if snapshot.state == FAILED and snapshot.stage is not None:
        return Verdict(translated=False, reason=snapshot.named(snapshot.stage).failure)
    return Verdict(translated=False, reason=f"tongtu exited with {code} before {snapshot.stage or 'the end'}" + (f": {said}" if said else ""))


def spent(snapshot: Snapshot) -> dict[str, float]:
    usages = [usage for stage in snapshot.stages if stage.manifest is not None for usage in usages_in(json.loads(stage.manifest.read_text(encoding="utf-8")))]
    return {name: round(sum(usage.get(name, 0) for usage in usages), 6) for name in USAGE_FIELDS}


def usages_in(value: object) -> Iterator[Mapping[str, float]]:
    if isinstance(value, Mapping):
        held = cast("Mapping[str, object]", value)
        usage = held.get("usage")
        if isinstance(usage, Mapping):
            yield cast("Mapping[str, float]", usage)
        for each in held.values():
            yield from usages_in(each)
    elif isinstance(value, list):
        for each in cast("list[object]", value):
            yield from usages_in(each)
