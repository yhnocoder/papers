import re
from collections.abc import Callable
from dataclasses import dataclass

from axv.common.pacing import Site
from axv.papers.target import Versioned

DOWNLOAD_TIMEOUT = 600.0
EXPORT = Site("export.arxiv.org", 0.0, burst=3, rest=1.0, timeout=DOWNLOAD_TIMEOUT)
CANONICAL_HOST = "arxiv.org"
CLASS_ATTRIBUTE = re.compile(rb'class="([^"]*)"')
CITATION, BIBLIOGRAPHY = b"ltx_cite", b"ltx_bibliography"


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    page: str
    file: str
    shortfall: Callable[[bytes], str | None]

    def url(self, paper: Versioned) -> str:
        return f"https://{EXPORT.host}/{self.page}/{paper.name}"

    def canonical(self, paper: Versioned) -> str:
        return f"https://{CANONICAL_HOST}/{self.page}/{paper.name}"


def classes_in(page: bytes) -> set[bytes]:
    return {name for match in CLASS_ATTRIBUTE.finditer(page) for name in match[1].split()}


def shortfall_of_page(page: bytes) -> str | None:
    classes = classes_in(page)
    if CITATION in classes and BIBLIOGRAPHY not in classes:
        return "its html breaks off before the end: it cites works but holds no bibliography"
    return None


def no_shortfall(_content: bytes) -> str | None:
    return None


ARXIV = Source("arxiv", "html", "arxiv.html", shortfall_of_page)
PDF = Source("pdf", "pdf", "arxiv.pdf", no_shortfall)
SOURCES = (ARXIV, PDF)
