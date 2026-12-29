from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Literal, cast

import pymupdf

from .figures import IMAGE, Figure

PDF_LOCK = Lock()
type Source = Literal["html", "pdf"]
SOURCES: tuple[Source, ...] = ("html", "pdf")
CONVERTER_VERSION: dict[Source, int] = {"html": 1, "pdf": 1}


class ConversionError(ValueError):
    pass


def wrap(line: str):
    while len(line) > 1000:
        cut = line.rfind(" ", 1, 1001)
        if cut < 0:
            yield line[:1000]
            line = line[1000:]
        else:
            yield line[:cut]
            line = line[cut + 1 :]
    yield line


def readable(text: str) -> str:
    return "\n".join(piece for line in text.split("\n") for piece in wrap(line))


@dataclass(frozen=True)
class Text:
    body: str
    appendix: str = ""
    references: str = ""
    figures: tuple[Figure, ...] = ()

    sections: tuple[tuple[str, str], ...] = ()
    exhibits: tuple[tuple[str, str], ...] = ()

    def figure_index(self) -> str:
        if not self.figures:
            return ""
        locations = {}
        for filename, text in (("paper.md", self.body), ("appendix.md", self.appendix)):
            for number, line in enumerate(readable(text).splitlines(), 1):
                for match in IMAGE.finditer(line):
                    locations.setdefault(match[0], f"{filename}:{number}")
        lines = []
        for fig in self.figures:
            where = next((locations[url] for url in fig.images if url in locations), "")
            lines.extend([f"## {fig.label} · {fig.id}", where, fig.caption, ""])
        return "\n".join(lines)

    def write(self, folder: Path) -> None:
        folder.mkdir(parents=True)
        (folder / "paper.md").write_text(readable(self.body), encoding="utf-8")
        if self.appendix:
            (folder / "appendix.md").write_text(readable(self.appendix) + "\n", encoding="utf-8")


def pdf_text(path: Path) -> Text:
    try:
        with PDF_LOCK, pymupdf.open(path) as pdf:
            body = "\n\n".join(cast(str, page.get_text()) for page in pdf).strip()
    except pymupdf.FileDataError as error:
        raise ConversionError(f"Cannot read {path}: {error}") from error
    if not body:
        raise ConversionError(f"No text in {path}")
    return Text(body + "\n")


def convert(path: Path, source: Source, name: str | None = None) -> Text:
    if source == "pdf":
        return pdf_text(path)
    from .latexml import to_markdown

    base = f"https://arxiv.org/html/{name}" if name else path.resolve().as_uri()
    text = to_markdown(path.read_text(encoding="utf-8", errors="replace"), base)
    if not text.body.strip():
        raise ConversionError(f"No text in {path}")
    return text
