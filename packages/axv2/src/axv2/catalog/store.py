import fcntl
import hashlib
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Self

import pyarrow as pa
import pyarrow.parquet as pq
from pydantic import AwareDatetime, BaseModel, Field, PositiveInt, field_serializer, model_validator

from .config import directory


class Scope(BaseModel):
    start: date
    categories: frozenset[str] = Field(min_length=1)

    @field_serializer("categories")
    def sorted_categories(self, categories: frozenset[str]) -> list[str]:
        return sorted(categories)


class Part(BaseModel):
    path: str = Field(pattern=r"^data/(?:[A-Za-z0-9_-]+/)*[A-Za-z0-9_-]+\.parquet$")
    bytes: PositiveInt
    rows: PositiveInt
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class Manifest(BaseModel):
    scope: Scope
    checked_at: AwareDatetime | None
    next_from: date
    last_harvest: dict[str, object] | None = None
    files: list[Part] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_paths(self) -> Self:
        if len({part.path for part in self.files}) != len(self.files):
            raise ValueError("Duplicate file in catalog.json")
        return self


def snapshot(root: Path | None) -> tuple[Manifest, list[str]]:
    folder = directory(root)
    path = folder / "catalog.json"
    if not path.is_file():
        raise FileNotFoundError(f"No catalog at {path}. Set AXV2_CATALOG_DIR to the parent of {folder.name}")
    manifest = Manifest.model_validate_json(path.read_bytes())
    files = []
    for part in manifest.files:
        file = folder / part.path
        if not file.is_file() or file.stat().st_size != part.bytes:
            raise OSError(f"Missing or incomplete catalog file: {file}")
        files.append(str(file))
    return manifest, files


SCHEMA = pa.schema(
    [
        pa.field("id", pa.string(), nullable=False),
        pa.field("version", pa.int32(), nullable=False),
        pa.field("submitted", pa.timestamp("ms", tz="UTC"), nullable=False),
        pa.field("first_submitted", pa.timestamp("ms", tz="UTC"), nullable=False),
        pa.field("oai_datestamp", pa.date32(), nullable=False),
        pa.field("title", pa.string(), nullable=False),
        pa.field("authors", pa.string(), nullable=False),
        pa.field("abstract", pa.string(), nullable=False),
        pa.field("cats", pa.list_(pa.field("element", pa.string())), nullable=False),
        pa.field("comments", pa.string()),
        pa.field("license", pa.string()),
        pa.field("journal_ref", pa.string()),
        pa.field("doi", pa.string()),
        pa.field("source", pa.string(), nullable=False),
    ]
)


@contextmanager
def writing(folder: Path) -> Iterator[None]:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


@contextmanager
def atomic(path: Path) -> Iterator[Path]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        partial = Path(temp.name)
    try:
        yield partial
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def save_manifest(folder: Path, manifest: Manifest) -> None:
    with atomic(folder / "catalog.json") as partial:
        partial.write_text(manifest.model_dump_json(indent=2) + "\n")


def digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def inspect_part(path: Path, relative: str) -> Part:
    with pq.ParquetFile(path) as parquet:
        if not parquet.schema_arrow.equals(SCHEMA):
            raise ValueError(f"Unexpected catalog schema: {path}")
        return Part(path=relative, bytes=path.stat().st_size, rows=parquet.metadata.num_rows, sha256=digest(path))


def write_part(folder: Path, relative: str, rows: list[dict]) -> Part:
    path = folder / relative
    if path.exists():
        raise FileExistsError(path)
    with atomic(path) as partial:
        pq.write_table(pa.Table.from_pylist(rows, schema=SCHEMA), partial, compression="zstd")
        return inspect_part(partial, relative)
