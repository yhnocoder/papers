import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from axv.common.files import replace_with
from axv.papers.target import Paper

VERSION = re.compile(r"v([1-9]\d*)")


@dataclass(frozen=True, slots=True)
class Copy:
    paper: Paper
    name: str
    path: Path


class Cache:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def copies(self, paper: Paper, names: Iterable[str]) -> list[Copy]:
        version = paper.version or max(self.versions(paper), default=None)
        if version is None:
            return []
        answered = paper.at_version(version)
        found = ((name, self.folder / answered.name / name) for name in names)
        return [Copy(answered, name, path) for name, path in found if path.is_file()]

    def versions(self, paper: Paper) -> list[int]:
        folders = (folder for folder in self.folder.glob(f"{paper.id}v*") if folder.is_dir())
        named = (VERSION.fullmatch(folder.name.removeprefix(paper.id)) for folder in folders)
        return [int(match[1]) for match in named if match]

    def keep(self, paper: Paper, version: int, name: str, content: bytes) -> Copy:
        kept = paper.at_version(version)
        path = self.folder / kept.name / name
        replace_with(path, content)
        return Copy(kept, name, path)
