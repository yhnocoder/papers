import hashlib
import json
import shutil
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.batch import FIELDS
from axv.recall.skill import COPIED, GUIDELINE, skill_folder

PAPERS = "papers.jsonl"
JUDGED = "judged.jsonl"
RUN = "run.json"
PAGES = "pages"
CHUNKS = "chunks"
RESULTS = "runs"
WORK = "work"
KEPT_SKILL = "skill"
SAME_SECOND_RUNS = 100
WITHDRAWN_FIELDS = ("id", "title", "comments")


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


@dataclass(frozen=True, slots=True)
class Batch:
    label: str
    source: Mapping[str, object]
    papers: Sequence[Mapping[str, Any]]
    withdrawn: Sequence[Mapping[str, Any]] | None = None


@dataclass(frozen=True, slots=True)
class Choices:
    model: str
    extra: str | None
    chunk_size: int
    page_size: int


def read_jsonl(path: Path) -> list[Any]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def jsonl_text(rows: Iterable[object]) -> str:
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)


def json_text(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=1) + "\n"


def chunk_folders(run: Run) -> list[Path]:
    return sorted((run.work / CHUNKS).iterdir())


def paper_text(paper: Mapping[str, Any]) -> str:
    details = [
        f"作者：{paper['authors']}" if paper.get("authors") else None,
        f"分类：{', '.join(paper['cats'])}" if paper.get("cats") else None,
        f"comment：{paper['comments']}" if paper.get("comments") else None,
    ]
    return "\n\n".join([f"## {paper['id']}", f"**{paper['title']}**", *filter(None, details), paper["abstract"]])


def write_pages(folder: Path, papers: Sequence[Mapping[str, Any]], size: int) -> None:
    folder.mkdir()
    for number, start in enumerate(range(0, len(papers), size), 1):
        (folder / f"{number:02d}.md").write_text("\n\n".join(paper_text(paper) for paper in papers[start : start + size]) + "\n", encoding="utf-8")


def write_chunk(folder: Path, papers: Sequence[Mapping[str, Any]], guideline: Path, page_size: int) -> None:
    skill = folder / COPIED
    shutil.copytree(skill_folder(), skill, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(guideline, skill / GUIDELINE)
    (folder / PAPERS).write_text(jsonl_text(papers), encoding="utf-8")
    write_pages(folder / PAGES, papers, page_size)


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


def stage(batch: Batch, folder: Path, guideline: Path, choices: Choices, started: datetime) -> Run:
    run = new_run(folder, batch.label, started)
    with removed_unless_whole(run):
        run.work.mkdir(parents=True)
        fill(run, batch, guideline, choices, started)
    return run


def fill(run: Run, batch: Batch, guideline: Path, choices: Choices, started: datetime) -> None:
    papers = [{name: paper.get(name) for name in FIELDS} for paper in batch.papers]
    shutil.copytree(skill_folder(), run.result / KEPT_SKILL, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(guideline, run.result / KEPT_SKILL / GUIDELINE)
    (run.result / PAPERS).write_text(jsonl_text(papers), encoding="utf-8")
    starts = range(0, len(papers), choices.chunk_size)
    width = max(2, len(str(len(starts))))
    for number, start in enumerate(starts, 1):
        write_chunk(run.work / CHUNKS / f"{number:0{width}d}", papers[start : start + choices.chunk_size], guideline, choices.page_size)
    described = {
        **batch.source,
        **asdict(choices),
        "started_at": started.isoformat(timespec="seconds"),
        "guideline": str(guideline),
        "guideline_sha256": hashlib.sha256(guideline.read_bytes()).hexdigest(),
        "papers": len(papers),
    }
    if batch.withdrawn is not None:
        described["withdrawn"] = [{name: paper.get(name) for name in WITHDRAWN_FIELDS} for paper in batch.withdrawn]
    (run.result / RUN).write_text(json_text(described), encoding="utf-8")
