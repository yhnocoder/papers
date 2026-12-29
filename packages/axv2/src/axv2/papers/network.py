import fcntl
import os
from pathlib import Path
from time import sleep, time

import httpx

from ..config import library_dir


def papers_dir() -> Path:
    return Path(os.getenv("AXV2_PAPERS_DIR", library_dir() / "papers")).expanduser()


def paper_folder(name: str) -> Path:
    return papers_dir() / name[:4] / name


def download(path: str) -> bytes | None:
    if os.getenv("AXV2_OFFLINE") == "1":
        raise FileNotFoundError(f"Offline, no cached copy of {path}")
    root = papers_dir()
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".arxiv").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        delay = 1 + os.fstat(lock.fileno()).st_mtime - time()
        if delay > 0:
            sleep(min(delay, 1))
        try:
            response = httpx.get(f"https://export.arxiv.org/{path}", headers={"User-Agent": "axv2/0.1"}, timeout=90)
        finally:
            os.utime(lock.fileno())
    if response.status_code == 404:
        return None
    if (
        path.startswith("html/")
        and response.status_code == 503
        and (
            response.reason_phrase == "Response object too large"
            or b"503 Response object too large" in response.content
        )
    ):
        return None
    return response.raise_for_status().content
