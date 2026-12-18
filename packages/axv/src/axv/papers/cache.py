from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from axv.common.files import replace_with
from axv.papers.target import Versioned


@dataclass(frozen=True, slots=True)
class Copy:
    paper: Versioned
    name: str
    path: Path


class Cache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def copies(self, paper: Versioned, names: Iterable[str]) -> list[Copy]:
        found = ((name, self.folder / paper.name / name) for name in names)
        return [Copy(paper, name, path) for name, path in found if path.is_file()]

    def keep(self, paper: Versioned, name: str, content: bytes) -> Copy:
        path = self.folder / paper.name / name
        replace_with(path, content)
        return Copy(paper, name, path)
