import gzip
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from axv.common.files import replace_with
from axv.common.storage import Bucket
from axv.common.uploads import Action, each_once, zipped
from axv.papers.sources import ARXIV, PDF, Source
from axv.papers.target import Versioned

PREFIX = "papers"
ZIPPED = ".gz"


def key_of(paper: Versioned, source: Source) -> str:
    return f"{PREFIX}/{paper.name}/{source.file}{ZIPPED if source is ARXIV else ''}"


@dataclass(frozen=True, slots=True)
class Shelf:
    bucket: Bucket

    def fetch(self, paper: Versioned, folder: Path) -> bool:
        page = self.bucket.get(key_of(paper, ARXIV))
        if page is not None and ARXIV.shortfall(content := gzip.decompress(page)) is None:
            replace_with(folder / ARXIV.file, content)
            return True
        pdf = self.bucket.get(key_of(paper, PDF))
        if pdf is not None:
            replace_with(folder / PDF.file, pdf)
            return True
        return False

    def uploads(self, cache: Path, papers: Iterable[Versioned], stderr: TextIO) -> list[Action]:
        held: dict[str, bytes] = {}
        for paper in papers:
            page, pdf = cache / paper.name / ARXIV.file, cache / paper.name / PDF.file
            if page.is_file() and ARXIV.shortfall(content := page.read_bytes()) is None:
                held[key_of(paper, ARXIV)] = zipped(content)
            elif pdf.is_file():
                held[key_of(paper, PDF)] = pdf.read_bytes()
        return each_once(self.bucket, held, stderr, f"Looking up {len(held)} arXiv originals in {self.bucket.name}")
