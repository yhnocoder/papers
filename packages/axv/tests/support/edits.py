import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any


def edited[T: (str, bytes)](text: T, old: T, new: T, count: int = -1) -> T:
    assert old in text, f"{old!r} is not in the data it should change"
    return text.replace(old, new, count)


def edited_by_pattern(text: str, pattern: str, replacement: str | Callable[[re.Match[str]], str], count: int = 0) -> str:
    changed, made = re.subn(pattern, replacement, text, count=count)
    assert made, f"{pattern!r} matches nothing in the data it should change"
    return changed


def fields_changed(row: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    unchanged = [name for name, value in changes.items() if name in row and row[name] == value]
    assert not unchanged, f"{unchanged} already hold those values in the data they should change"
    return row | changes


def rows_in(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text().splitlines()]


def rows_written(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def rows_changed(path: Path, change: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    rows = rows_in(path)
    changed = [change(row) for row in rows]
    assert changed != rows, f"no row of {path.name} was changed"
    rows_written(path, changed)


class Strings:
    def __init__(self, old: str, new: str, count: int) -> None:
        self.old, self.new, self.left = old, new, count

    def __call__(self, value: Any) -> Any:
        if isinstance(value, dict):
            return {name: self(inner) for name, inner in value.items()}
        if isinstance(value, list):
            return [self(inner) for inner in value]
        if isinstance(value, str) and self.left != 0 and self.old in value:
            times = value.count(self.old) if self.left < 0 else min(self.left, value.count(self.old))
            self.left -= times if self.left > 0 else 0
            return value.replace(self.old, self.new, times)
        return value


def strings_edited(value: Any, old: str, new: str, count: int = -1) -> Any:
    editing = Strings(old, new, count)
    changed = editing(value)
    assert changed != value, f"{old!r} is in no string of the data it should change"
    return changed


def files_in(folder: Path) -> list[str]:
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())
