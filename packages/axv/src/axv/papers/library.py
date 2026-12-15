from collections.abc import Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from axv.errors import AxvError
from axv.papers.cache import Cache, Copy
from axv.papers.sources import Source
from axv.papers.target import Paper
from axv.web import OK, Get, Reply, WebError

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
    def __init__(self, cache: Cache, get: Get, sources: Sequence[Source]) -> None:
        self.cache = cache
        self.get = get
        self.sources = sources

    def obtain(self, paper: Paper, *, refresh: bool) -> Obtained:
        return (None if refresh else self.kept(paper)) or self.download(paper)

    def kept(self, paper: Paper) -> Obtained | None:
        by_file = {source.file: source for source in self.sources}
        copies = self.cache.copies(paper, by_file)
        return Obtained(copies[0], by_file[copies[0].name], cached=True) if copies else None

    def download(self, paper: Paper) -> Obtained:
        lacking: list[str] = []
        for source in self.sources:
            reply = self.answer(source.url(paper))
            if reply is None:
                lacking.append(f"it has no {source.page} of it")
                continue
            version = paper.version or source.version_in(paper, reply)
            if version is None:
                lacking.append(f"its {source.page} does not state a version")
                continue
            return Obtained(self.cache.keep(paper, version, source.file, reply.body), source, cached=False)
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
