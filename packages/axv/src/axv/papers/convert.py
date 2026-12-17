import json
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Protocol, TextIO

from axv.common.errors import AxvError
from axv.common.files import replace_with
from axv.papers import latexml, pdf
from axv.papers.library import Obtained
from axv.papers.rendering import APPENDIX, BODY, REFERENCES, ConversionError, Rendering
from axv.papers.target import Asked, Local

HTML, PDF = "html", "pdf"
FILES = {BODY: "paper.md", APPENDIX: "appendix.md", REFERENCES: "references.md"}
META = "meta.json"
FROM_A_FILE: Mapping[str, object] = {"id": None, "version": None, "source": "file", "cached": None, "downloaded_at": None}


def rendered(kind: str, content: bytes, base_url: str) -> Rendering:
    if kind == PDF:
        return pdf.to_text(content)
    return latexml.to_markdown(content.decode("utf-8", errors="replace"), base_url)


def chars_of(rendering: Rendering) -> Mapping[str, int]:
    return {part: len(text) for part, text in rendering.parts.items()}


class Delivery(Protocol):
    def delivered(self, text: str, name: str, rendering: Rendering, about: Mapping[str, object]) -> None: ...

    def missed(self, text: str, error: AxvError) -> None: ...


class ToFolder:
    def __init__(self, root: Path, tell: Callable[[str, Mapping[str, object]], None]) -> None:
        self.root = root
        self.tell = tell

    def delivered(self, text: str, name: str, rendering: Rendering, about: Mapping[str, object]) -> None:
        folder = self.root / name
        for part, file in FILES.items():
            if part in rendering.parts:
                replace_with(folder / file, rendering.parts[part].encode())
            else:
                (folder / file).unlink(missing_ok=True)
        meta = {**about, **rendering.counts, "chars": chars_of(rendering), "axv_version": version("axv")}
        replace_with(folder / META, (json.dumps(meta, ensure_ascii=False, indent=1) + "\n").encode())
        counted = {"chars": chars_of(rendering), "conversion_errors": rendering.counts.get("conversion_errors")}
        self.tell(text, {"ok": True, **about, **counted, "path": str(folder)})

    def missed(self, text: str, error: AxvError) -> None:
        self.tell(text, {"ok": False, "error": str(error)})


class ToStream:
    def __init__(self, stdout: TextIO, stderr: TextIO, parts: Sequence[str]) -> None:
        self.stdout = stdout
        self.stderr = stderr
        self.parts = parts

    def delivered(self, text: str, name: str, rendering: Rendering, about: Mapping[str, object]) -> None:  # noqa: ARG002
        self.stdout.write("\n".join(filter(None, (rendering.parts.get(part) for part in self.parts))))

    def missed(self, text: str, error: AxvError) -> None:  # noqa: ARG002
        self.stderr.write(f"axv: {error}\n")


class Conversion:
    def __init__(self, delivery: Delivery) -> None:
        self.delivery = delivery
        self.any_failed = False

    def local(self, local: Local) -> None:
        kind = PDF if local.path.suffix.lower() == f".{PDF}" else HTML
        self.convert(local.text, local.path.stem, (kind, local.path, ""), FROM_A_FILE)

    def obtained(self, each: Asked, got: Obtained) -> None:
        copy = got.copy
        about = {
            "id": copy.paper.id,
            "version": copy.paper.version,
            "source": got.source.name,
            "cached": got.cached,
            "downloaded_at": datetime.fromtimestamp(copy.path.stat().st_mtime, UTC).isoformat(timespec="seconds"),
        }
        self.convert(each.text, copy.paper.name, (got.source.page, copy.path, got.source.canonical(copy.paper)), about)

    def missed(self, each: Asked, error: AxvError) -> None:
        self.delivery.missed(each.text, error)

    def convert(self, text: str, name: str, original: tuple[str, Path, str], about: Mapping[str, object]) -> None:
        kind, path, base_url = original
        try:
            rendering = rendered(kind, path.read_bytes(), base_url)
        except ConversionError as error:
            self.any_failed = True
            self.delivery.missed(text, error)
        else:
            self.delivery.delivered(text, name, rendering, about)
