import re
from dataclasses import dataclass

NOTE = "note.md"
DRAWN = "figures/"
TITLE = re.compile(r"# (?P<title>\S.*)")
IMAGE = re.compile(r"!\[(?P<caption>[^\]]*)\]\((?P<src>[^)\s]*)\)")
MARK = re.compile(r"\[\[(?!@)(?P<id>[^\]|]+)(?:\|(?P<shown>[^\]]+))?\]\]")
COUNTED = re.compile(r"[\u3400-\u9fff\u3000-\u303f\uff01-\uff5e]|[A-Za-z0-9]+(?:[.'-][A-Za-z0-9]+)*")
FORMULA = re.compile(r"\$\$(?P<display>.+?)\$\$|\$(?P<inline>[^$\n]+)\$", re.DOTALL)


@dataclass(frozen=True, slots=True)
class Image:
    line: int
    caption: str
    src: str

    @property
    def drawn(self) -> bool:
        return self.src.startswith(DRAWN)


@dataclass(frozen=True, slots=True)
class Formula:
    tex: str
    display: bool


@dataclass(frozen=True, slots=True)
class Note:
    title: str | None
    body: str
    images: list[Image]
    marks: list[str]
    formulas: list[Formula]


def formula_of(match: re.Match[str]) -> Formula:
    display = match["display"] is not None
    return Formula(match["display"] if display else match["inline"], display=display)


def parsed(text: str) -> Note:
    lines = text.strip("\n").split("\n")
    heading = TITLE.fullmatch(lines[0].strip()) if lines else None
    rest = lines[1:] if heading else lines
    first = 2 if heading else 1
    body = "\n".join(rest).strip()
    images = [Image(number, match["caption"].strip(), match["src"]) for number, line in enumerate(rest, first) for match in IMAGE.finditer(line)]
    return Note(
        title=heading["title"].strip() if heading else None,
        body=body,
        images=images,
        marks=[match["id"].strip() for match in MARK.finditer(body)],
        formulas=[formula_of(match) for match in FORMULA.finditer(body)],
    )


def length(note: Note) -> int:
    shown = MARK.sub(lambda match: match["shown"] or match["id"], IMAGE.sub("", note.body))
    return len(COUNTED.findall(shown))
