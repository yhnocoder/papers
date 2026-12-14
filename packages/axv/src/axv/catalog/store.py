import json
import os
import re
from collections.abc import Container, Generator, Iterable, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from enum import Enum
from itertools import count
from pathlib import Path
from typing import Any
from uuid import uuid4

import pyarrow as pa
import pyarrow.parquet as pq
from pyarrow import fs

from axv.catalog.record import Record
from axv.catalog.text import one_line
from axv.errors import AxvError

STATE = "state.json"
DATA_FOLDER = "data"
DAILY = f"{DATA_FOLDER}/daily"
BASE_PATTERN = f"{DATA_FOLDER}/base-<date>.parquet"
DAY = r"\d{4}-\d{2}-\d{2}"
DATA_NAMES = re.compile(rf"{DATA_FOLDER}/(base-{DAY}|\d{{4}}-\d{{2}})\.parquet|{DAILY}/{DAY}-[1-9]\d*\.parquet")
DATA = ".parquet"
PARTIAL = ".partial"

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


class StoreError(AxvError):
    pass


class Holding(Enum):
    NOTHING = "nothing"
    CATALOG = "catalog"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Held:
    versions: dict[str, set[int]]
    latest_datestamp: date | None


def base_name(latest: date) -> str:
    return BASE_PATTERN.replace("<date>", latest.isoformat())


def is_data_name(name: str) -> bool:
    return DATA_NAMES.fullmatch(name) is not None


def require_data_name(folder: Path, path: Path) -> None:
    if not is_data_name(path.relative_to(folder).as_posix()):
        expected = f"{BASE_PATTERN}, {DATA_FOLDER}/<year>-<month>.parquet and {DAILY}/<date>-<number>.parquet"
        raise StoreError(f"{path} is not a data file of the catalog, which are named {expected}; move it out of {folder / DATA_FOLDER}")


def publish(partial: Path, path: Path) -> None:
    try:
        os.link(partial, path)
    except FileExistsError:
        raise StoreError(f"{path} already exists; a data file is never written twice") from None


def strangers(names: Iterable[str]) -> list[str]:
    return sorted(name for name in names if name != STATE and not is_data_name(name))


def next_daily_name(day: date, taken: Container[str]) -> str:
    names = (f"{DAILY}/{day.isoformat()}-{number}{DATA}" for number in count(1))
    return next(name for name in names if name not in taken)


def state_text(state: Mapping[str, Any]) -> str:
    return json.dumps(state, ensure_ascii=False, indent=1) + "\n"


def held_of(read: Iterable[Mapping[str, list[Any]]]) -> Held:
    versions: dict[str, set[int]] = {}
    datestamps: set[date] = set()
    for columns in read:
        for identifier, version in zip(columns["id"], columns["version"], strict=True):
            versions.setdefault(identifier, set()).add(version)
        datestamps.update(columns["oai_datestamp"])
    return Held(versions, max(datestamps, default=None))


def key_columns(file: Path | str, filesystem: fs.FileSystem | None = None) -> dict[str, list[Any]]:
    try:
        return pq.read_table(file, columns=["id", "version", "oai_datestamp"], filesystem=filesystem).to_pydict()  # pyright: ignore[reportUnknownMemberType]
    except (pa.ArrowInvalid, KeyError) as error:
        raise StoreError(f"{file} cannot be read as a data file of the catalog: {one_line(str(error))}") from None


def parquet_bytes(records: Sequence[Record]) -> bytes:
    sink = pa.BufferOutputStream()
    with pq.ParquetWriter(sink, SCHEMA, compression="zstd") as writer:
        writer.write_table(table_of(records))
    return sink.getvalue().to_pybytes()


def table_of(records: Sequence[Record]) -> pa.Table:
    ordered = sorted(records, key=lambda record: (record.id, record.version))
    columns = {name: [getattr(record, name) for record in ordered] for name in SCHEMA.names}
    return pa.Table.from_pydict(columns, schema=SCHEMA)  # pyright: ignore[reportUnknownMemberType]


class Store:
    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def holding(self) -> Holding:
        if not self.folder.exists():
            return Holding.NOTHING
        if not self.folder.is_dir():
            return Holding.OTHER
        entries = [entry.relative_to(self.folder) for entry in self.folder.rglob("*")]
        if not entries:
            return Holding.NOTHING
        return Holding.CATALOG if all(is_catalog_entry(entry) for entry in entries) else Holding.OTHER

    def data_files(self) -> list[Path]:
        found: list[Path] = []
        for path in sorted((self.folder / DATA_FOLDER).rglob("*")):
            if not path.is_file() or DATA not in path.name or path.name.endswith(PARTIAL):
                continue
            require_data_name(self.folder, path)
            found.append(path)
        return found

    def shown(self, name: str = "") -> str:
        return str(self.folder / name)

    def held(self) -> Held:
        return held_of(key_columns(file) for file in self.data_files())

    def daily_name(self, day: date) -> str:
        return next_daily_name(day, self.sizes())

    def sizes(self) -> dict[str, int]:
        return {path.relative_to(self.folder).as_posix(): path.stat().st_size for path in self.data_files()}

    def add(self, name: str, records: Sequence[Record]) -> None:
        with self.writing(name) as partial, pq.ParquetWriter(partial, SCHEMA, compression="zstd") as writer:
            writer.write_table(table_of(records))

    @contextmanager
    def writing(self, name: str) -> Generator[Path]:
        path = self.folder / name
        require_data_name(self.folder, path)
        if path.exists():
            raise StoreError(f"{path} already exists; a data file is never written twice")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f"{path.name}.{uuid4().hex}{PARTIAL}")
        try:
            yield partial
            publish(partial, path)
        finally:
            partial.unlink(missing_ok=True)

    def read_state(self) -> dict[str, Any] | None:
        path = self.folder / STATE
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def write_state(self, state: Mapping[str, Any]) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        partial = self.folder / (STATE + PARTIAL)
        partial.write_text(state_text(state), encoding="utf-8")
        partial.replace(self.folder / STATE)


def is_catalog_entry(entry: Path) -> bool:
    match entry.as_posix().split("/"):
        case [name]:
            return name in (STATE, DATA_FOLDER)
        case [folder, name] if folder == DATA_FOLDER:
            return f"{folder}/{name}" == DAILY or name.endswith((DATA, PARTIAL))
        case [folder, daily, name]:
            return f"{folder}/{daily}" == DAILY and name.endswith((DATA, PARTIAL))
        case _:
            return False
