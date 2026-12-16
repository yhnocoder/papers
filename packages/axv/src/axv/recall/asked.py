import hashlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import TextIO

from axv.papers.commands import named
from axv.papers.target import TargetError, parse_target

DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{8}")
COMMENT = "#"


@dataclass(frozen=True, slots=True)
class Asked:
    day: date | None
    ids: list[str]

    @property
    def label(self) -> str:
        if self.day is not None:
            return f"date-{self.day.isoformat()}"
        return "papers-" + hashlib.sha256(" ".join(sorted(self.ids)).encode()).hexdigest()[:8]

    @property
    def source(self) -> dict[str, object]:
        return {"date": self.day.isoformat()} if self.day is not None else {"ids": self.ids}


def asked_of(texts: Iterable[str], stdin: TextIO, directory: Path) -> Asked:
    days: list[date] = []
    ids: list[str] = []
    for text in named(texts, stdin):
        if DAY.fullmatch(text):
            days.append(day_of(text))
        else:
            ids += ids_of(text, directory)
    if days and ids:
        raise TargetError("name either one DATE, for its batch, or the papers to judge, not both")
    if len(days) > 1:
        raise TargetError(f"name one DATE, not {len(days)}: {', '.join(day.isoformat() for day in days)}")
    return Asked(days[0], []) if days else Asked(None, list(dict.fromkeys(ids)))


def day_of(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise TargetError(f"{text} is not a day written YYYY-MM-DD or YYYYMMDD") from None


def ids_of(text: str, directory: Path) -> list[str]:
    try:
        return [parse_target(text).id]
    except TargetError as error:
        path = directory / text
        if not path.is_file():
            raise TargetError(f"{error}; no file of that name exists either") from None
    return [paper_in(path, number, fields[0]) for number, fields in lines_of(path)]


def paper_in(path: Path, number: int, text: str) -> str:
    try:
        return parse_target(text).id
    except TargetError as error:
        raise TargetError(f"{path} line {number}: {error}") from None


def lines_of(path: Path) -> Iterator[tuple[int, list[str]]]:
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if fields := line.split(COMMENT, 1)[0].split():
            yield number, fields
