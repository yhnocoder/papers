import re
from collections.abc import Callable
from dataclasses import dataclass

from axv.pacing import Site
from axv.papers.target import Paper
from axv.web import Reply

EXPORT = Site("export.arxiv.org", 0.0, burst=3, rest=1.0)
CANONICAL_HOST = "arxiv.org"


@dataclass(frozen=True, slots=True)
class Source:
    name: str
    page: str
    file: str
    version_in: Callable[[Paper, Reply], int | None]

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


ARXIV = Source("arxiv", "html", "arxiv.html", version_in_watermark)
PDF = Source("pdf", "pdf", "arxiv.pdf", version_in_file_name)
SOURCES = (ARXIV, PDF)
