import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from axv.catalog.record import VERSION
from axv.environment import Environment
from axv.errors import AxvError

FILE_NAME = "axv.toml"
VARIABLE = "AXV_CONFIG"


class ConfigError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Scope:
    categories: frozenset[str]
    start: date

    def covers(self, cats: Iterable[str], first_submitted: datetime) -> bool:
        return first_submitted.astimezone(UTC).date() >= self.start and not self.categories.isdisjoint(cats)


def find_config(named: Path | None, environment: Environment) -> Path:
    found = nearest_config(named, environment)
    if found is None:
        fallback = environment.home / ".config" / FILE_NAME
        raise ConfigError(f"no {FILE_NAME} in {environment.directory} or any folder above it, nor at {fallback}; pass --config or set {VARIABLE}")
    return found


def nearest_config(named: Path | None, environment: Environment) -> Path | None:
    chosen = named or environment.variables.get(VARIABLE)
    if chosen:
        path = environment.directory / chosen
        if not path.is_file():
            raise ConfigError(f"{path}: no such config file")
        return path
    folders = (environment.directory, *environment.directory.parents)
    candidates = (*(folder / FILE_NAME for folder in folders), environment.home / ".config" / FILE_NAME)
    return next((candidate for candidate in candidates if candidate.is_file()), None)


def read_scope(path: Path) -> Scope:
    settings = catalog_settings(path)
    try:
        return scope_from(settings)
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from None


def local_directory(named: Path | None, config: Path | None, environment: Environment) -> Path:
    if named is not None:
        return environment.directory / named
    found = nearest_config(config, environment)
    configured = None if found is None else configured_directory(found)
    return configured or environment.home / ".cache" / "axv" / "catalog" / VERSION


def configured_directory(path: Path) -> Path | None:
    settings = catalog_settings(path)
    folder: object = settings.get("dir") if isinstance(settings, Mapping) else None
    if folder is None:
        return None
    if not isinstance(folder, str) or not folder.strip():
        raise ConfigError(f"{path}: [catalog] dir must be a folder path")
    return path.parent / Path(folder).expanduser()


def read_bucket(path: Path) -> str:
    settings = catalog_settings(path)
    remote: object = settings.get("remote") if isinstance(settings, Mapping) else None
    bucket: object = cast("Mapping[str, object]", remote).get("bucket") if isinstance(remote, Mapping) else None
    if not isinstance(bucket, str) or not bucket.strip():
        raise ConfigError(f"{path}: [catalog.remote] bucket must name the bucket that holds the catalog")
    return bucket.strip()


def catalog_settings(path: Path) -> Mapping[str, Any] | None:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle).get("catalog")
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from None


def scope_from(settings: Mapping[str, Any] | None) -> Scope:
    if not isinstance(settings, Mapping):
        raise ConfigError("the [catalog] section is missing")
    listed: object = settings.get("categories")
    entries = cast("list[object]", listed) if isinstance(listed, list) else []
    categories = [entry for entry in entries if isinstance(entry, str)]
    if not categories or len(categories) != len(entries):
        raise ConfigError("[catalog] categories must be a list with at least one category name")
    start = settings.get("start")
    if type(start) is not date:
        raise ConfigError("[catalog] start must be a date written without quotes, like 2026-01-01")
    return Scope(frozenset(categories), start)
