import os
from pathlib import Path

from ..config import library_dir
from ..config import settings as project_settings

VERSION = "v2026-12-24"


def directory(root: Path | None = None) -> Path:
    if root is None:
        root = Path(os.environ.get("AXV2_CATALOG_DIR", library_dir() / "catalog"))
    return root.expanduser().resolve() / VERSION


def settings() -> dict:
    return project_settings()["catalog"]
