import re
from collections.abc import Sequence
from functools import cached_property
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, PositiveInt

from .fetch import fetch, valid
from .network import paper_folder
from .text import SOURCES, ConversionError, Source, Text, convert

ID = r"[0-9]{2}(?:0[1-9]|1[0-2])\.[0-9]{4,5}"
NAME = re.compile(rf"({ID})(?:v([1-9][0-9]*))?")


class Paper(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    id: str = Field(pattern=rf"^{ID}$")
    version: PositiveInt

    @property
    def name(self) -> str:
        return f"{self.id}v{self.version}"

    @property
    def folder(self) -> Path:
        return paper_folder(self.name)

    def path(self, source: Source) -> Path:
        if source not in SOURCES:
            raise ValueError(f"Invalid source: {source}")
        return self.folder / f"arxiv.{source}"

    def available(self) -> list[Source]:
        return [source for source in SOURCES if valid(self.path(source), source)]

    def fetch(self, source: Source | None = None, *, refresh: bool = False) -> Source:
        return fetch(self, source, refresh=refresh).source

    @cached_property
    def _texts(self) -> dict[Source, tuple[tuple[int, ...], Text]]:
        return {}

    def text(self, source: Source) -> Text:
        path = self.path(source)
        stat = path.stat()
        stamp = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        cached = self._texts.get(source)
        if cached and cached[0] == stamp:
            return cached[1]
        if not valid(path, source):
            raise ConversionError(f"Incomplete {source}: {path}")
        text = convert(path, source, self.name)
        self._texts[source] = stamp, text
        return text

    @property
    def html_text(self) -> Text:
        return self.text("html")

    @property
    def pdf_text(self) -> Text:
        return self.text("pdf")

    def __getstate__(self):
        state = super().__getstate__()
        state["__dict__"] = {k: v for k, v in state["__dict__"].items() if k != "_texts"}
        return state


def parse(value: str) -> Paper | str:
    url = urlsplit(value)
    if (
        url.scheme in ("http", "https")
        and url.hostname in ("arxiv.org", "www.arxiv.org", "export.arxiv.org")
        and (match := re.fullmatch(r"/(?:abs|pdf|html)/([^/]+)/?", url.path))
    ):
        value = match[1].removesuffix(".pdf")
    if not (match := NAME.fullmatch(value)):
        raise ValueError(f"Invalid arXiv ID or URL: {value!r}")
    if match[2]:
        return Paper(id=match[1], version=int(match[2]))
    return value


def resolve_many(values: list[str]) -> list[Paper]:
    parsed = [parse(value) for value in values]
    ids = list(dict.fromkeys(item for item in parsed if isinstance(item, str)))
    latest = {}
    if ids:
        from ..catalog import lookup

        latest = {record.id: record.paper for record in lookup(ids)}
    return [latest[item] if isinstance(item, str) else item for item in parsed]


def resolve(value: str) -> Paper:
    return resolve_many([value])[0]


def paper_names(papers: Sequence[str | Paper]) -> list[str]:
    if not isinstance(papers, list):
        raise TypeError("Pass a list of arXiv IDs or Paper objects")
    if len({type(p) for p in papers}) > 1:
        raise TypeError("Use one input type per list")
    names = []
    seen = set()
    for p in papers:
        if type(p) is Paper:
            name = p.name
        elif isinstance(p, str):
            name = p
        else:
            raise TypeError("Expected an arXiv ID or Paper")
        names.append(name)
        if not (match := NAME.fullmatch(name)):
            raise ValueError(f"Invalid arXiv ID: {name!r}")
        if match[1] in seen:
            raise ValueError(f"Duplicate arXiv ID: {match[1]}")
        seen.add(match[1])
    return names
