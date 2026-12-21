from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from axv.common.config import ConfigError, expanded, nearest_config, settings_of
from axv.common.environment import Environment
from axv.common.storage import Bucket, StorageError, storage_of

PART = "pipeline"
SECTION = "remote"
WHERE = f"{PART}.{SECTION}"
BUCKET_KEYS = ("pool", "translations")
CREDENTIALS = "credentials"
DEFAULT_CREDENTIALS = "~/.config/axv/r2-write.env"
ENDPOINT = "AXV_S3_ENDPOINT"
POOL_KEYS = (ENDPOINT, "AXV_POOL_S3_ACCESS_KEY_ID", "AXV_POOL_S3_SECRET_ACCESS_KEY")
TRANSLATIONS_KEYS = (ENDPOINT, "AXV_ZH_S3_ACCESS_KEY_ID", "AXV_ZH_S3_SECRET_ACCESS_KEY")
EXPORT = "export "
QUOTES = "\"'"


@dataclass(frozen=True, slots=True)
class Buckets:
    pool: str
    translations: str
    credentials: Path


@dataclass(frozen=True, slots=True)
class Remote:
    buckets: Buckets
    variables: Mapping[str, str]
    now: Callable[[], datetime]

    @property
    def ready(self) -> bool:
        return all(self.variables.get(name) for name in {*POOL_KEYS, *TRANSLATIONS_KEYS})

    @property
    def pool(self) -> Bucket:
        return self.bucket(POOL_KEYS, self.buckets.pool)

    @property
    def translations(self) -> Bucket:
        return self.bucket(TRANSLATIONS_KEYS, self.buckets.translations)

    def bucket(self, keys: tuple[str, str, str], name: str) -> Bucket:
        try:
            return Bucket(storage_of(keys, self.variables, self.now), name)
        except StorageError as error:
            raise StorageError(f"{error}, in the environment or in {self.buckets.credentials}") from None


def buckets_in(path: Path, home: Path) -> Buckets | None:
    part = settings_of(path, PART)
    held: object = part.get(SECTION) if isinstance(part, Mapping) else None
    if held is None:
        return None
    if not isinstance(held, Mapping):
        raise ConfigError(f"{path}: [{WHERE}] must be a section")
    settings = cast("Mapping[str, Any]", held)
    known = (*BUCKET_KEYS, CREDENTIALS)
    if unknown := [name for name in settings if name not in known]:
        raise ConfigError(f"{path}: [{WHERE}] has no setting {', '.join(unknown)}; its settings are {', '.join(known)}")
    named = {name: settings.get(name) for name in BUCKET_KEYS}
    if wrong := [name for name, bucket in named.items() if not isinstance(bucket, str) or not bucket.strip()]:
        raise ConfigError(f"{path}: [{WHERE}] {' and '.join(wrong)} must name a bucket")
    credentials: object = settings.get(CREDENTIALS, DEFAULT_CREDENTIALS)
    if not isinstance(credentials, str) or not credentials.strip():
        raise ConfigError(f"{path}: [{WHERE}] {CREDENTIALS} must be the path of a file")
    return Buckets(str(named["pool"]).strip(), str(named["translations"]).strip(), path.parent / expanded(credentials, home))


def file_variables(file: Path) -> dict[str, str]:
    if not file.is_file():
        return {}
    found: dict[str, str] = {}
    for line in file.read_text(encoding="utf-8").splitlines():
        stated = line.strip().removeprefix(EXPORT).strip()
        if not stated or stated.startswith("#") or "=" not in stated:
            continue
        name, _, value = stated.partition("=")
        value = value.strip()
        found[name.strip()] = value[1:-1] if len(value) > 1 and value[0] == value[-1] and value[0] in QUOTES else value
    return found


def remote_for(buckets: Buckets | None, environment: Environment) -> Remote | None:
    if buckets is None:
        return None
    return Remote(buckets, {**file_variables(buckets.credentials), **environment.variables}, environment.now)


def configured_remote(config: Path | None, environment: Environment) -> Remote | None:
    found = nearest_config(config, environment)
    return None if found is None else remote_for(buckets_in(found, environment.home), environment)
