import json
import os
import shutil
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from axv.common.errors import AxvError

RUN = "run.json"
RESULTS = "runs"
WORK = "work"
LOCK = "lock"
SAME_SECOND_RUNS = 100
RUN_DEPTH = 4
REFERENCE_DEPTH = 3


class RunError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Run:
    name: str
    stage: str
    result: Path
    work: Path
    folder: Path

    @classmethod
    def at(cls, folder: Path, stage: str, label: str, name: str) -> "Run":
        return cls(name, stage, folder / stage / RESULTS / label / name, folder / stage / WORK / label / name, folder)

    @classmethod
    def of(cls, result: Path) -> "Run":
        return cls.at(result.parents[3], result.parents[2].name, result.parent.name, result.name)

    @property
    def label(self) -> str:
        return self.result.parent.name

    @property
    def full_name(self) -> str:
        return f"{self.stage}/{self.label}/{self.name}"

    def part(self, step: str) -> "Run":
        return Run(self.name, self.stage, self.result / step, self.work / step, self.folder)


def recorded(path: Path, folder: Path) -> str:
    return path.relative_to(folder).as_posix() if path.is_relative_to(folder) else str(path)


def located(value: str, folder: Path) -> Path:
    return folder / value


def reference(result: Path, folder: Path) -> str:
    return Run.of(result).full_name if result.is_relative_to(folder) and len(result.relative_to(folder).parts) == RUN_DEPTH else str(result)


def referenced(value: str, folder: Path) -> Path:
    path = Path(value)
    if not path.is_absolute() and len(path.parts) == REFERENCE_DEPTH:
        return Run.at(folder, *path.parts).result
    if path.is_absolute() and len(path.parts) > RUN_DEPTH and (here := folder.joinpath(*path.parts[-RUN_DEPTH:])).is_dir():
        return here
    return located(value, folder)


def read_jsonl(path: Path) -> list[Any]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_json(path: Path) -> Any:  # noqa: ANN401
    return json.loads(path.read_text(encoding="utf-8"))


def section(held: Mapping[str, Any], name: str) -> dict[str, Any]:
    found = held.get(name)
    return cast("dict[str, Any]", found) if isinstance(found, dict) else {}


def jsonl_text(rows: Iterable[object]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def write_whole(path: Path, text: str) -> None:
    written = path.with_name(f".{path.name}.{os.getpid()}")
    written.write_text(text, encoding="utf-8")
    written.replace(path)


def new_run(folder: Path, stage: str, label: str, started: datetime) -> Run:
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    (folder / stage / RESULTS / label).mkdir(parents=True, exist_ok=True)
    for number in range(1, SAME_SECOND_RUNS + 1):
        run = Run.at(folder, stage, label, stamp if number == 1 else f"{stamp}-{number}")
        try:
            run.result.mkdir()
        except FileExistsError:
            continue
        return run
    raise RunError(f"{SAME_SECOND_RUNS} runs of {label} already started at {stamp}")


@contextmanager
def removed_unless_whole(run: Run) -> Generator[None]:
    try:
        yield
    except BaseException:
        shutil.rmtree(run.result, ignore_errors=True)
        shutil.rmtree(run.work, ignore_errors=True)
        raise
