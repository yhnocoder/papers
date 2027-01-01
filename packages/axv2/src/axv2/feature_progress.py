import os
from contextlib import suppress
from pathlib import Path


def stopping() -> bool:
    path = os.getenv("AXV_FEATURE_PROGRESS")
    return bool(path and Path(path + ".stop").exists())


def report(stage: str) -> None:
    if path := os.getenv("AXV_FEATURE_PROGRESS"):
        with suppress(OSError), Path(path).open("a", encoding="utf-8") as stream:
            stream.write(stage + "\n")


def writing_stage(folder: Path, reviewer: bool) -> str:
    if (folder / "reader-report.md").is_file():
        return "revising"
    if reviewer and (folder / "draft.md").is_file():
        return "reviewing"
    return "writing"
