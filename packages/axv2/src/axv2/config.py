import os
from pathlib import Path


def settings() -> dict:
    import tomllib

    configured = os.environ.get("AXV2_CONFIG")
    if configured:
        path = Path(configured).expanduser()
    else:
        cwd = Path.cwd()
        path = next(
            (p / "axv.toml" for p in (cwd, *cwd.parents) if (p / "axv.toml").is_file()),
            Path.home() / ".config/axv.toml",
        )
    with path.open("rb") as file:
        return tomllib.load(file)
