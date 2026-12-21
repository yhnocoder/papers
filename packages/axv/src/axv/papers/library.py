from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from axv.common.buckets import configured_remote
from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.pacing import pacing_of
from axv.common.web import OK, Get, Reply, WebError
from axv.papers.cache import Cache, Copy
from axv.papers.config import cache_folder
from axv.papers.shelf import Shelf
from axv.papers.sources import EXPORT, Source
from axv.papers.target import Versioned

NOT_THERE = 404
REFUSALS = frozenset({403, 429, 503})


class AbsentError(AxvError):
    pass


class TroubleError(AxvError):
    pass


class RefusedError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Obtained:
    copy: Copy
    source: Source
    cached: bool


class Library:
    def __init__(self, cache: Cache, get: Get, sources: Sequence[Source], shelf: Shelf | None = None) -> None:
        self.cache = cache
        self.get = get
        self.sources = sources
        self.shelf = shelf

    def obtain(self, paper: Versioned, *, refresh: bool) -> Obtained:
        if refresh:
            return self.download(paper, refresh=refresh)
        return self.kept(paper) or self.shelved(paper) or self.download(paper, refresh=refresh)

    def shelved(self, paper: Versioned) -> Obtained | None:
        if self.shelf is None or not self.shelf.fetch(paper, self.cache.folder / paper.name):
            return None
        return self.kept(paper)

    def kept(self, paper: Versioned) -> Obtained | None:
        by_file = {source.file: source for source in self.sources}
        whole = (copy for copy in self.cache.copies(paper, by_file) if by_file[copy.name].shortfall(copy.path.read_bytes()) is None)
        copy = next(whole, None)
        return None if copy is None else Obtained(copy, by_file[copy.name], cached=True)

    def download(self, paper: Versioned, *, refresh: bool) -> Obtained:
        lacking: list[str] = []
        for source in self.sources:
            held = [] if refresh else self.cache.copies(paper, [source.file])
            if held:
                copy = held[0]
            else:
                reply = self.answer(source.url(paper))
                if reply is None:
                    lacking.append(f"it has no {source.page} of it")
                    continue
                copy = self.cache.keep(paper, source.file, reply.body)
            shortfall = source.shortfall(copy.path.read_bytes())
            if shortfall is None:
                return Obtained(copy, source, cached=bool(held))
            lacking.append(shortfall)
        raise AbsentError(f"arXiv does not offer {paper.name}: {' and '.join(lacking)}")

    def answer(self, url: str) -> Reply | None:
        host = urlsplit(url).hostname
        try:
            reply = self.get(url)
        except WebError as error:
            raise TroubleError(str(error)) from None
        if reply.status in REFUSALS:
            later = reply.headers.get("Retry-After")
            told = f", asking to wait {later} seconds" if later else ""
            raise RefusedError(
                f"arXiv refused a request: {host} answered {reply.status} for {url}{told}; more requests right after a refusal look like an attack to arXiv"
            )
        if reply.status == NOT_THERE:
            return None
        if reply.status != OK:
            raise TroubleError(f"{host} answered {reply.status} for {url}")
        return reply


def arxiv_library(folder: Path | None, config: Path | None, sources: Sequence[Source], environment: Environment) -> Library:
    cache = Cache(cache_folder(folder, config, environment))
    remote = configured_remote(config, environment)
    shelf = Shelf(remote.pool) if remote is not None and remote.ready else None
    return Library(cache, pacing_of(environment).paced(environment.fetch, EXPORT), sources, shelf)
