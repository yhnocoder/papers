import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO
from urllib.parse import urlsplit

from axv.common.errors import AxvError

STDIN = "-"
PAPER = re.compile(r"(?P<id>\d{2}(?P<month>\d{2})\.\d{4,5})(?:v(?P<version>[1-9]\d*))?")
OLD_STYLE = re.compile(r"[a-z-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?")
HOSTS = frozenset({"arxiv.org", "www.arxiv.org"})
PAGES = frozenset({"abs", "pdf", "html"})
ADDRESS_STARTS = ("http://", "https://")
CENTURY = 2000
MONTHS = range(1, 13)


class TargetError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Paper:
    id: str
    version: int | None = None

    @property
    def name(self) -> str:
        return self.id if self.version is None else f"{self.id}v{self.version}"

    @property
    def month(self) -> tuple[int, int]:
        return CENTURY + int(self.id[:2]), int(self.id[2:4])

    def at_version(self, version: int) -> "Paper":
        return Paper(self.id, version)


@dataclass(frozen=True, slots=True)
class Asked:
    text: str
    paper: Paper


@dataclass(frozen=True, slots=True)
class Local:
    text: str
    path: Path


def parse_target(text: str) -> Paper:
    if text.startswith(ADDRESS_STARTS):
        return paper_at(text)
    paper = paper_named(text)
    if paper is None:
        raise TargetError(f"{text} is not an arXiv identifier or an arXiv address")
    return paper


def paper_named(text: str) -> Paper | None:
    match = PAPER.fullmatch(text)
    if match is None:
        if OLD_STYLE.fullmatch(text):
            raise TargetError(f"{text} is an identifier of the old style, which axv does not support")
        return None
    if int(match["month"]) not in MONTHS:
        raise TargetError(f"{text} names a month that does not exist")
    return Paper(match["id"], int(match["version"]) if match["version"] else None)


def paper_at(address: str) -> Paper:
    parts = urlsplit(address)
    if parts.hostname not in HOSTS:
        raise TargetError(f"{address} is not an address on arxiv.org")
    page, _, rest = parts.path.strip("/").partition("/")
    if page not in PAGES or not rest:
        raise TargetError(f"{address} is not the abs, pdf or html page of a paper")
    paper = paper_named(rest.removesuffix(".pdf"))
    if paper is None:
        raise TargetError(f"{address} holds no arXiv identifier")
    return paper


def named(targets: Iterable[str], stdin: TextIO) -> Iterator[str]:
    for target in targets:
        if target == STDIN:
            yield from (line.strip() for line in stdin if line.strip())
        else:
            yield target
