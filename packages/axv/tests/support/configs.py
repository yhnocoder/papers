import json
import tomllib
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

from support import running


def merged(settings: Mapping[str, Any], changes: Mapping[str, Any]) -> dict[str, Any]:
    both = dict(settings)
    for name, value in changes.items():
        both[name] = merged(both[name], value) if isinstance(value, Mapping) and isinstance(both.get(name), Mapping) else value
    return both


def value_text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int | float):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Path):
        return json.dumps(str(value))
    if isinstance(value, str):
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(map(value_text, value)) + "]"
    raise TypeError(f"no TOML value is written for {value!r}")


def tables(settings: Mapping[str, Any], where: tuple[str, ...] = ()) -> list[str]:
    plain = [f"{name} = {value_text(value)}" for name, value in settings.items() if not isinstance(value, Mapping)]
    written = [f"[{'.'.join(where)}]\n" + "".join(line + "\n" for line in plain)] if where and (plain or not settings) else []
    inner = [table for name, value in settings.items() if isinstance(value, Mapping) for table in tables(value, (*where, name))]
    return written + inner


def config_text(settings: Mapping[str, Any]) -> str:
    text = "\n".join(tables(settings))
    assert tomllib.loads(text) == plain_values(settings), text
    return text


def plain_values(settings: Mapping[str, Any]) -> dict[str, Any]:
    return {name: plain_values(value) if isinstance(value, Mapping) else str(value) if isinstance(value, Path) else value for name, value in settings.items()}


def written_config(path: Path, settings: Mapping[str, Any]) -> Path:
    path.write_text(config_text(settings))
    return path


def placed(tmp_path: Path, *parts: str) -> Path:
    path = tmp_path.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


def in_repo(tmp_path: Path, variables: dict[str, str] | None = None):
    return running.environment(tmp_path / "repo" / "packages" / "axv", tmp_path / "home", variables=variables or {})
