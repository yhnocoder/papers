import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from axv.common.environment import Environment
from axv.common.errors import AxvError

FILE_NAME = "axv.toml"
VARIABLE = "AXV_CONFIG"


class ConfigError(AxvError):
    pass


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


def local_folder(part: str, default: Path, named: Path | None, config: Path | None, environment: Environment) -> Path:
    if named is not None:
        return environment.directory / named
    found = nearest_config(config, environment)
    configured = None if found is None else configured_folder(found, part, environment.home)
    return configured or environment.cache / default


def configured_folder(path: Path, part: str, home: Path) -> Path | None:
    settings = settings_of(path, part)
    folder: object = settings.get("dir") if isinstance(settings, Mapping) else None
    if folder is None:
        return None
    if not isinstance(folder, str) or not folder.strip():
        raise ConfigError(f"{path}: [{part}] dir must be a folder path")
    return path.parent / expanded(folder, home)


def expanded(written: str, home: Path) -> Path:
    given = Path(written)
    if given.parts[:1] == ("~",):
        return home.joinpath(*given.parts[1:])
    return given.expanduser()


def settings_of(path: Path, part: str) -> Mapping[str, Any] | None:
    try:
        with path.open("rb") as handle:
            return tomllib.load(handle).get(part)
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as error:
        raise ConfigError(f"{path}: {error}") from None
