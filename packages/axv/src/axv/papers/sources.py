import re
from collections.abc import Callable
from dataclasses import dataclass

from axv.common.pacing import Site
from axv.common.web import Reply
from axv.papers.target import Paper

EXPORT = Site("export.arxiv.org", 0.0, burst=3, rest=1.0)
CANONICAL_HOST = "arxiv.org"
CLASS_ATTRIBUTE = re.compile(rb'class="([^"]*)"')
CITATION, BIBLIOGRAPHY = b"ltx_cite", b"ltx_bibliography"


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    page: str
    file: str
    version_in: Callable[[Paper, Reply], int | None]
    shortfall: Callable[[bytes], str | None]

    def url(self, paper: Paper) -> str:
        return f"https://{EXPORT.host}/{self.page}/{paper.name}"

    def canonical(self, paper: Paper) -> str:
        return f"https://{CANONICAL_HOST}/{self.page}/{paper.name}"


def version_in_watermark(paper: Paper, reply: Reply) -> int | None:
    match = re.search(rb"arXiv:" + re.escape(paper.id.encode()) + rb"v([1-9]\d*)", reply.body)
    return int(match[1]) if match else None


def version_in_file_name(paper: Paper, reply: Reply) -> int | None:
    match = re.search(re.escape(paper.id) + r"v([1-9]\d*)\.pdf", reply.headers.get("Content-Disposition", ""))
    return int(match[1]) if match else None


def classes_in(page: bytes) -> set[bytes]:
    return {name for match in CLASS_ATTRIBUTE.finditer(page) for name in match[1].split()}


def shortfall_of_page(page: bytes) -> str | None:
    classes = classes_in(page)
    if CITATION in classes and BIBLIOGRAPHY not in classes:
        return "its html breaks off before the end: it cites works but holds no bibliography"
    return None


def no_shortfall(_content: bytes) -> str | None:
    return None


ARXIV = Source("arxiv", "html", "arxiv.html", version_in_watermark, shortfall_of_page)
PDF = Source("pdf", "pdf", "arxiv.pdf", version_in_file_name, no_shortfall)
SOURCES = (ARXIV, PDF)
