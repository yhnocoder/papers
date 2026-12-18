from pathlib import Path
from uuid import uuid4

PARTIAL = ".partial"


def folders_in(folder: Path) -> list[Path]:
    return sorted(each for each in folder.iterdir() if each.is_dir()) if folder.is_dir() else []


def partial_beside(path: Path) -> Path:
    return path.with_name(f"{path.name}.{uuid4().hex}{PARTIAL}")


def replace_with(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = partial_beside(path)
    try:
        partial.write_bytes(content)
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
