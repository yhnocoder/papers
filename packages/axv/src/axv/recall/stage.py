import json
import os
import shutil
from collections.abc import Callable, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.skill import CHECK, copied_skill, role_of

PAPERS = "papers.jsonl"
JUDGED = "judged.jsonl"
RUN = "run.json"
CHUNKS = "chunks"
RESULTS = "runs"
WORK = "work"
KEPT_SKILL = "skill"
LOCK = "lock"
SAME_SECOND_RUNS = 100


class StageError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Run:
    name: str
    result: Path
    work: Path

    @classmethod
    def at(cls, folder: Path, label: str, name: str) -> "Run":
        return cls(name, folder / RESULTS / label / name, folder / WORK / label / name)

    @property
    def label(self) -> str:
        return self.result.parent.name

    @classmethod
    def of(cls, result: Path) -> "Run":
        return cls(result.name, result, result.parent.parent.parent / WORK / result.parent.name / result.name)

    def part(self, step: str) -> "Run":
        return Run(self.name, self.result / step, self.work / step)


@dataclass(frozen=True, slots=True)
class Batch:
    label: str
    source: Mapping[str, object]
    papers: Sequence[Mapping[str, Any]]
    withdrawn: Sequence[Mapping[str, Any]] | None = None


def read_jsonl(path: Path) -> list[Any]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_json(path: Path) -> Any:  # noqa: ANN401
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl_text(rows: Iterable[object]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def write_whole(path: Path, text: str) -> None:
    written = path.with_name(f".{path.name}.{os.getpid()}")
    written.write_text(text, encoding="utf-8")
    written.replace(path)


def chunk_folders(part: Run) -> list[Path]:
    folder = part.work / CHUNKS
    return sorted(folder.iterdir()) if folder.is_dir() else []


def staged(part: Run) -> bool:
    return (part.result / PAPERS).is_file()


def new_run(folder: Path, label: str, started: datetime) -> Run:
    stamp = started.strftime("%Y%m%dT%H%M%SZ")
    (folder / RESULTS / label).mkdir(parents=True, exist_ok=True)
    for number in range(1, SAME_SECOND_RUNS + 1):
        run = Run.at(folder, label, stamp if number == 1 else f"{stamp}-{number}")
        try:
            run.result.mkdir()
        except FileExistsError:
            continue
        return run
    raise StageError(f"{SAME_SECOND_RUNS} runs of {label} already started at {stamp}")


@contextmanager
def removed_unless_whole(run: Run) -> Generator[None]:
    try:
        yield
    except BaseException:
        shutil.rmtree(run.result, ignore_errors=True)
        shutil.rmtree(run.work, ignore_errors=True)
        raise


def kept_skill_of(part: Run, chunk: str) -> Path:
    kept = part.result / KEPT_SKILL
    own = kept / role_of(chunk)
    return own if (own / CHECK).is_file() else kept


def stage[T](part: Run, papers: Sequence[Mapping[str, Any]], groups: Sequence[Sequence[T]], write: Callable[[Path, Sequence[T]], None]) -> None:
    width = max(2, len(str(len(groups))))
    stage_named(part, papers, {f"{number:0{width}d}": group for number, group in enumerate(groups, 1)}, write)


def stage_named[T](part: Run, papers: Sequence[Mapping[str, Any]], groups: Mapping[str, Sequence[T]], write: Callable[[Path, Sequence[T]], None]) -> None:
    shutil.rmtree(part.work / CHUNKS, ignore_errors=True)
    part.work.mkdir(parents=True, exist_ok=True)
    for name, group in groups.items():
        folder = part.work / CHUNKS / name
        shutil.copytree(kept_skill_of(part, name), folder / copied_skill(part.result.name), ignore=shutil.ignore_patterns("__pycache__"))
        write(folder, group)
    (part.result / PAPERS).write_text(jsonl_text(papers), encoding="utf-8")
