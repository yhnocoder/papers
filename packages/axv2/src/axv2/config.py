import json
import os
import tomllib
from pathlib import Path


def config_dir() -> Path:
    return Path.home() / ".config/axv"


def library_dir() -> Path:
    override = os.getenv("AXV_LIBRARY")
    if override:
        return Path(override).expanduser().resolve()
    config = config_dir() / "settings.json"
    if config.is_file():
        value = json.loads(config.read_text(encoding="utf-8")).get("library")
        if value is not None:
            folder = Path(value).expanduser()
            if not folder.is_absolute():
                raise ValueError(f"Expected an absolute library path in {config}")
            return folder.resolve()
    return Path.home() / ".local/share/axv"


def cache_dir() -> Path:
    return Path.home() / ".cache/axv"


def settings() -> dict:
    configured = os.environ.get("AXV2_CONFIG")
    if configured:
        path = Path(configured)
    else:
        cwd = Path.cwd()
        path = next(
            (p / "axv.toml" for p in (cwd, *cwd.parents) if (p / "axv.toml").is_file()),
            config_dir() / "config.toml",
        )
    with path.expanduser().open("rb") as file:
        return tomllib.load(file)
