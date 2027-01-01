import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, model_validator

from .glossary import Note as GlossaryNote
from .glossary import ReadingTerms
from .papers import Paper
from .papers.figures import image_path
from .papers.paper import ID

IMAGE = re.compile(r'!\[((?:\[\[.*?\]\]|[^\]\n])+)\]\(([^)\s]+)(?: "width=(50|60|70|80|100)%")?\)')
LINK = re.compile(rf"(?<!!)\[(?P<label>[^\[\]\n]+)\]\(https://arxiv\.org/abs/(?P<id>{ID})v(?P<version>[1-9][0-9]*)\)")


class BriefingSection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    body: str

    @model_validator(mode="after")
    def validate_body(self) -> Self:
        body = self.body
        if re.search(r"(?m)^\s*#|^\s*(?:=+|-+)\s*$", body):
            raise ValueError("Write the briefing as paragraphs without a title or headings")
        papers = self.papers
        if not papers or re.search(r"\]\(|\[\[|://", LINK.sub("", body)):
            raise ValueError("Use only inline citations like [label](https://arxiv.org/abs/YYMM.NNNNNv1)")
        return self

    @property
    def papers(self) -> list[Paper]:
        return [Paper(id=m["id"], version=int(m["version"])) for m in LINK.finditer(self.body)]


class Briefing(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    interested: BriefingSection | None = None
    skim: BriefingSection | None = None

    def markdown(self) -> str:
        if self.interested and self.skim:
            return f"**Interested**\n\n{self.interested.body}\n\n**Skim**\n\n{self.skim.body}"
        section = self.interested or self.skim
        return section.body if section else ""


class Note(GlossaryNote):
    kind: Literal["skim", "interested", "featured"]
    original_title: str


@dataclass(frozen=True)
class ReadingResult:
    note: Note
    figures: dict[str, bytes]
    draft: str
    reader_report: str | None = None
    process: str | None = None

    def export(self, directory: Path | str) -> Path:
        folder = Path(directory)
        for name in self.figures:
            if not name or Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"Invalid figure filename: {name!r}")
        folder.mkdir(parents=True)
        files = {
            "metadata.json": self.note.model_dump_json(exclude={"title", "body", "terms"}, indent=2, exclude_none=True)
            + "\n",
            "note.md": f"# {self.note.title}\n\n{self.note.body}\n",
            "terms.json": ReadingTerms(terms=self.note.terms).model_dump_json(indent=2, exclude_none=True) + "\n",
            "draft.md": self.draft,
            "reader-report.md": self.reader_report,
            "process.md": self.process,
        }
        for name, content in files.items():
            if content is not None:
                (folder / name).write_text(content, encoding="utf-8")
        if self.figures:
            (folder / "figures").mkdir()
            for name, content in self.figures.items():
                path = image_path(folder, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
        return folder

    @classmethod
    def load(cls, directory: Path | str) -> Self:
        folder = Path(directory)
        metadata = json.loads((folder / "metadata.json").read_bytes())
        title, separator, body = (folder / "note.md").read_bytes().decode().partition("\n\n")
        if not separator or not title.startswith("# ") or not body.strip():
            raise ValueError(f"Invalid note in {folder}")
        terms = ReadingTerms.model_validate_json((folder / "terms.json").read_bytes())
        note = Note.model_validate(dict(metadata, title=title[2:], body=body.removesuffix("\n"), terms=terms.terms))
        images = folder / "figures"
        figures = {
            path.relative_to(images).as_posix(): image_path(folder, path.relative_to(images).as_posix()).read_bytes()
            for path in images.rglob("*")
            if path.is_file()
        }

        def optional(name: str) -> str | None:
            path = folder / name
            return path.read_bytes().decode() if path.is_file() else None

        return cls(
            note,
            figures,
            (folder / "draft.md").read_bytes().decode(),
            optional("reader-report.md"),
            optional("process.md"),
        )
