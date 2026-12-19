from pathlib import Path


class Unprepared(BaseException):
    pass


PROBLEMS: list[str] = []
WATCHED: list[Path] = []


def unprepared(problem: str) -> Unprepared:
    PROBLEMS.append(problem)
    return Unprepared(problem)


def watch(record: Path) -> None:
    WATCHED.append(record)


def drained() -> list[str]:
    found = PROBLEMS + [line for record in WATCHED if record.is_file() for line in record.read_text().splitlines()]
    PROBLEMS.clear()
    WATCHED.clear()
    return found
