import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from axv.common.environment import Environment
from axv.common.files import replace_with
from axv.papers.library import TroubleError, arxiv_library
from axv.papers.sources import CANONICAL_HOST, EXPORT, SOURCES

FIGURES = "figures"
FIGURE = re.compile(r"!\[[^\]]*\]\((?P<url>https://" + re.escape(CANONICAL_HOST) + r"/html/(?P<name>\d{4}\.\d{4,5}v\d+)/(?P<file>[^)\s]+))\)")


@dataclass(frozen=True, slots=True)
class Figure:
    url: str
    name: str
    file: str
    text: str
    line: int

    @property
    def download(self) -> str:
        return f"https://{EXPORT.host}/html/{self.name}/{self.file}"


@dataclass(frozen=True, slots=True)
class Obtained:
    figure: Figure
    path: Path


def figures_in(text: str, named: str) -> list[Figure]:
    found: dict[str, Figure] = {}
    for number, line in enumerate(text.split("\n"), 1):
        for match in FIGURE.finditer(line):
            if ".." not in PurePosixPath(match["file"]).parts:
                found.setdefault(match["url"], Figure(match["url"], match["name"], match["file"], named, number))
    return list(found.values())


def obtained_figures(figures: Sequence[Figure], config: Path | None, environment: Environment) -> tuple[list[Obtained], dict[str, str]]:
    library = arxiv_library(None, config, SOURCES, environment)
    obtained: list[Obtained] = []
    missed: dict[str, str] = {}
    for figure in figures:
        kept = library.cache.folder / figure.name / FIGURES / figure.file
        if not kept.is_file():
            try:
                reply = library.answer(figure.download)
            except TroubleError as error:
                missed[figure.url] = str(error)
                continue
            if reply is None:
                missed[figure.url] = "arXiv does not offer it"
                continue
            replace_with(kept, reply.body)
        obtained.append(Obtained(figure, kept))
    return obtained, missed
