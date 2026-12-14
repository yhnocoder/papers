import re

PARAGRAPH_BREAK = re.compile(r"\n(?=\s)")


def one_line(text: str | None) -> str:
    return " ".join((text or "").split())


def optional_line(text: str | None) -> str | None:
    return one_line(text) or None


def paragraphs(text: str | None) -> str:
    lines = (one_line(part) for part in PARAGRAPH_BREAK.split(text or ""))
    return "\n".join(line for line in lines if line)
