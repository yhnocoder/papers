import json
import mimetypes
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from .storage import Storage, ensure_schema, target


def build(content: bytes, root: Path) -> None:
    web = Path(os.getenv("AXV2_WEB_DIR", Path(__file__).resolve().parents[5] / "apps/web"))
    source = root / "magazine.json"
    source.write_bytes(content)
    process = subprocess.run(
        ["node", "site/build.ts", "--magazine", str(source), "--out", str(root)],
        cwd=web,
        check=False,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if process.returncode:
        raise RuntimeError(process.stderr.strip() or "Web build failed")


def upload_assets(storage: Storage, folder: Path) -> None:
    existing = storage.keys("assets/")

    def upload(file: Path):
        mime = mimetypes.guess_type(file)[0] or "application/octet-stream"
        storage.put(f"assets/{file.name}", file.read_bytes(), mime)

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(upload, (file for file in folder.iterdir() if f"assets/{file.name}" not in existing)))


def publish_web(day: str | date, *, local: Path | str | None = None, force: bool = False) -> bool:
    day = date.fromisoformat(day).isoformat() if isinstance(day, str) else day.isoformat()
    storage = target(local)
    ensure_schema(storage)
    rows = storage.batch([("SELECT magazine_revision,web_source FROM publications WHERE day=?", [day])])[0]
    if not rows:
        raise ValueError(f"No published magazine for {day}")
    source = rows[0]["magazine_revision"]
    if not force and rows[0]["web_source"] == source:
        return False
    content = storage.get(f"magazines/{source}/magazine.json")
    if sha256(content).hexdigest() != source:
        raise ValueError(f"Damaged magazine for {day}")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        build(content, root)
        html = (root / day / "index.html").read_bytes()
        counts = (root / day / "counts.json").read_text(encoding="utf-8")
        json.loads(counts)
        upload_assets(storage, root / "_assets")
        revision = sha256(html).hexdigest()
        storage.put(f"web/{revision}/index.html", html, "text/html; charset=utf-8")
    updated = storage.batch(
        [
            (
                """UPDATE publications SET web_source=?,web_revision=?,web_counts=?
           WHERE day=? AND magazine_revision=? RETURNING day""",
                [source, revision, counts, day, source],
            )
        ]
    )[0]
    if not updated:
        raise RuntimeError(f"{day} changed during typesetting. Rebuild the latest magazine.")
    return True
