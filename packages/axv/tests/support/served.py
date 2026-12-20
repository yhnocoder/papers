from dataclasses import dataclass
from email import message_from_string
from functools import cache
from pathlib import Path
from typing import Any

from support.boundary import unprepared

from axv.common.web import Reply, WebError

FOLDER = Path(__file__).parent.parent / "fixtures" / "papers"
WATERMARK = b"arXiv:2606.06038v1 [cs.CL] 04 Jun 2026"
CATALOG = FOLDER / "catalog"
CATALOG_SETTINGS = {"catalog": {"dir": CATALOG}}
HTML = "https://export.arxiv.org/html/"
PDFS = "https://export.arxiv.org/pdf/"


@cache
def contents(relative: str) -> bytes:
    return (FOLDER / relative).read_bytes()


@dataclass(frozen=True)
class Saved:
    status: int
    body: str
    headers: str | None = None

    def answer(self) -> tuple[int, bytes, str]:
        return self.status, contents(self.body), contents(self.headers).decode() if self.headers else ""


NOT_THERE = Saved(404, "2606.02755/html.body", "2606.02755/html.headers")
AS_ARXIV_SERVED = {
    HTML + "2606.06038v1": Saved(200, "2606.06038v1/arxiv.html"),
    HTML + "2606.02755v1": NOT_THERE,
    PDFS + "2606.02755v1": Saved(200, "2606.02755/arxiv.pdf", "2606.02755/pdf.headers"),
    HTML + "2612.17333v1": Saved(200, "2612.17333v1/arxiv.html"),
    PDFS + "2612.17333v1": Saved(200, "2612.17333v1/arxiv.pdf", "2612.17333v1/pdf.headers"),
}
LAZY = {
    "PAGE": lambda: contents("2606.06038v1/arxiv.html"),
    "PDF": lambda: contents("2606.02755/arxiv.pdf"),
    "PDF_HEADERS": lambda: contents("2606.02755/pdf.headers").decode(),
    "NO_PAGE": NOT_THERE.answer,
    "BROKEN_OFF_PAGE": lambda: contents("2612.17333v1/arxiv.html"),
    "BROKEN_OFF_PDF": lambda: contents("2612.17333v1/arxiv.pdf"),
}


def __getattr__(name: str) -> Any:
    if name not in LAZY:
        raise AttributeError(name)
    return LAZY[name]()


class Arxiv:
    def __init__(self, **changed):
        self.answers = AS_ARXIV_SERVED | {address: answer if isinstance(answer, tuple | list) else (answer, b"", "") for address, answer in changed.items()}
        self.requests = []
        self.allowed = {}
        self.lacking = []

    def without(self, *papers):
        self.answers |= {where + paper: NOT_THERE for paper in papers for where in (HTML, PDFS)}
        return self

    def without_anything_under(self, address):
        self.lacking.append(address)
        return self

    def serving(self, address, *answers):
        self.answers[address] = list(answers)
        return self

    def fetch(self, url, seconds):
        self.allowed[url] = seconds
        return self.get(url)

    def get(self, url):
        self.requests.append(url)
        if url in self.answers:
            answer = self.answers[url]
        elif any(url.startswith(address) for address in self.lacking):
            answer = NOT_THERE
        else:
            raise unprepared(f"arXiv was asked for {url}, which the test did not prepare")
        if isinstance(answer, list):
            answer = answer.pop(0) if len(answer) > 1 else answer[0]
        if isinstance(answer, Saved):
            answer = answer.answer()
        if answer == "unreachable":
            raise WebError("export.arxiv.org could not be reached: timed out")
        status, body, headers = answer if isinstance(answer, tuple) else (answer, b"", "")
        return Reply(url, status, body, message_from_string(headers))
