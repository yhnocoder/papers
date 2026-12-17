from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, cast

from axv.catalog.record import VERSION
from axv.common.config import ConfigError, local_folder, settings_of
from axv.common.environment import Environment

PART = "catalog"


@dataclass(frozen=True, slots=True)
class Scope:
    categories: frozenset[str]
    start: date

    def covers(self, cats: Iterable[str], first_submitted: datetime) -> bool:
        return first_submitted.astimezone(UTC).date() >= self.start and not self.categories.isdisjoint(cats)


def read_scope(path: Path) -> Scope:
    settings = settings_of(path, PART)
    try:
        return scope_from(settings)
    except ConfigError as error:
        raise ConfigError(f"{path}: {error}") from None


def local_directory(named: Path | None, config: Path | None, environment: Environment) -> Path:
    return local_folder(PART, Path(PART) / VERSION, named, config, environment)


def read_bucket(path: Path) -> str:
    settings = settings_of(path, PART)
    remote: object = settings.get("remote") if isinstance(settings, Mapping) else None
    bucket: object = cast("Mapping[str, object]", remote).get("bucket") if isinstance(remote, Mapping) else None
    if not isinstance(bucket, str) or not bucket.strip():
        raise ConfigError(f"{path}: [catalog.remote] bucket must name the bucket that holds the catalog")
    return bucket.strip()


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
