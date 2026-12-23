import shutil
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from axv.common.files import folders_in
from axv.pipeline.runtime.agents.skills import copied_skill
from axv.pipeline.runtime.runs import Run, json_text, jsonl_text, read_json
from axv.skills.checking import PAPERS

CHUNKS = "chunks"
KEPT_SKILL = "skill"
CHUNK_SKILLS = "chunks.json"


def chunk_folders(part: Run) -> list[Path]:
    return folders_in(part.work / CHUNKS)


def prepared(part: Run) -> bool:
    return (part.result / PAPERS).is_file()


def kept_skill(part: Run, skill: str) -> Path:
    return part.result / KEPT_SKILL / skill


def chunk_skills(part: Run) -> dict[str, str]:
    return read_json(part.result / CHUNK_SKILLS)


def kept_skill_of(part: Run, chunk: str) -> Path:
    return kept_skill(part, chunk_skills(part)[chunk])


def write_chunks[T](
    part: Run, skill: str, papers: Sequence[Mapping[str, Any]], groups: Sequence[Sequence[T]], write: Callable[[Path, Sequence[T]], None]
) -> None:
    width = max(2, len(str(len(groups))))
    write_named_chunks(part, papers, {f"{number:0{width}d}": (skill, group) for number, group in enumerate(groups, 1)}, write)


def write_named_chunks[T](
    part: Run, papers: Sequence[Mapping[str, Any]], chunks: Mapping[str, tuple[str, Sequence[T]]], write: Callable[[Path, Sequence[T]], None]
) -> None:
    shutil.rmtree(part.work / CHUNKS, ignore_errors=True)
    part.work.mkdir(parents=True, exist_ok=True)
    for name, (skill, group) in chunks.items():
        folder = part.work / CHUNKS / name
        shutil.copytree(kept_skill(part, skill), folder / copied_skill(part.stage), ignore=shutil.ignore_patterns("__pycache__"))
        write(folder, group)
    (part.result / CHUNK_SKILLS).write_text(json_text({name: skill for name, (skill, _group) in chunks.items()}), encoding="utf-8")
    (part.result / PAPERS).write_text(jsonl_text(papers), encoding="utf-8")


def grouped_by[T](items: Sequence[T], length: Callable[[T], int], size: int, chars: int | None) -> list[list[T]]:
    groups: list[list[T]] = []
    current: list[T] = []
    total = 0
    for item in items:
        if current and (len(current) == size or (chars is not None and total + length(item) > chars)):
            groups.append(current)
            current, total = [], 0
        current.append(item)
        total += length(item)
    return [*groups, current] if current else groups
