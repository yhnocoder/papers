import os
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4

from pyarrow import fs

from axv.catalog.record import VERSION, Record
from axv.catalog.signing import Credentials, Message, signed
from axv.catalog.store import STATE, Held, held_of, is_data_name, key_columns, next_daily_name, parquet_bytes, state_text, strangers
from axv.catalog.text import one_line
from axv.common import web
from axv.common.errors import AxvError

ENDPOINT = "AXV_CATALOG_S3_ENDPOINT"
ACCESS_KEY_ID = "AXV_CATALOG_S3_ACCESS_KEY_ID"
SECRET_ACCESS_KEY = "AXV_CATALOG_S3_SECRET_ACCESS_KEY"  # noqa: S105
FOLDER_SCHEME = "file"
REGION = "auto"
CHUNK = 16 << 20
ONLY_IF_ABSENT = {"if-none-match": "*"}
JSON = ".json"
ALREADY_THERE = frozenset({409, 412})
SUCCESS = range(200, 300)
ERROR_CODE = re.compile(rb"<Code>([A-Za-z]+)</Code>")

Report = Callable[[int], None]
Send = Callable[[str, str, Mapping[str, str], bytes | None, Report], tuple[int, bytes]]


class RemoteError(AxvError):
    pass


class AlreadyThereError(RemoteError):
    pass


class Writer(Protocol):
    def create(self, name: str, content: bytes, report: Report) -> None: ...

    def replace(self, name: str, content: bytes) -> None: ...


@dataclass(frozen=True, slots=True)
class FolderWriter:
    root: Path

    def create(self, name: str, content: bytes, report: Report) -> None:
        path = self.root / name
        partial = self.partial(path, content)
        try:
            os.link(partial, path)
            report(len(content))
        except FileExistsError:
            raise AlreadyThereError(name) from None
        finally:
            partial.unlink(missing_ok=True)

    def replace(self, name: str, content: bytes) -> None:
        path = self.root / name
        self.partial(path, content).replace(path)

    def partial(self, path: Path, content: bytes) -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(f".{path.name}.{uuid4().hex}")
        partial.write_bytes(content)
        return partial


@dataclass(frozen=True, slots=True)
class S3Writer:
    endpoint: str
    root: str
    credentials: Credentials
    now: Callable[[], datetime]
    send: Send

    def create(self, name: str, content: bytes, report: Report) -> None:
        status, answer = self.put(name, content, ONLY_IF_ABSENT, report)
        if status in ALREADY_THERE:
            raise AlreadyThereError(name)
        require_success(name, status, answer)

    def replace(self, name: str, content: bytes) -> None:
        require_success(name, *self.put(name, content, {}, web.unreported))

    def put(self, name: str, content: bytes, condition: Mapping[str, str], report: Report) -> tuple[int, bytes]:
        url = f"{self.endpoint.rstrip('/')}/{quote(f'{self.root}/{name}')}"
        headers = {"content-type": "application/json" if name.endswith(JSON) else "application/octet-stream", **condition}
        return self.send("PUT", url, signed(Message("PUT", url, headers, content), self.credentials, self.now()), content, report)


def require_success(name: str, status: int, answer: bytes) -> None:
    if status not in SUCCESS:
        code = ERROR_CODE.search(answer)
        raise RemoteError(f"{name} was not written: the storage answered {status}{' ' + code[1].decode() if code else ''}")


@dataclass(frozen=True, slots=True)
class Remote:
    filesystem: fs.FileSystem
    root: str
    name: str
    writer: Writer

    def files(self) -> dict[str, int]:
        try:
            listed = self.filesystem.get_file_info(fs.FileSelector(self.root, recursive=True, allow_not_found=True))
        except OSError as error:
            raise RemoteError(f"{self.name} cannot be listed: {one_line(str(error))}") from None
        return {info.path.removeprefix(self.root + "/"): info.size or 0 for info in listed if info.type == fs.FileType.File}

    def read(self, name: str) -> bytes:
        try:
            with self.filesystem.open_input_stream(f"{self.root}/{name}") as source:
                return source.read()
        except OSError as error:
            raise RemoteError(f"{self.name}/{name} cannot be read: {one_line(str(error))}") from None

    def download(self, name: str, target: Path, report: Callable[[int], None]) -> None:
        try:
            with self.filesystem.open_input_stream(f"{self.root}/{name}") as source, target.open("wb") as sink:
                while chunk := source.read(CHUNK):
                    sink.write(chunk)
                    report(len(chunk))
        except OSError as error:
            raise RemoteError(f"{self.name}/{name} cannot be downloaded: {one_line(str(error))}") from None

    def key_columns(self, name: str) -> dict[str, list[Any]]:
        try:
            return key_columns(f"{self.root}/{name}", self.filesystem)
        except OSError as error:
            raise RemoteError(f"{self.name}/{name} cannot be read: {one_line(str(error))}") from None

    def create(self, name: str, content: bytes, report: Report = web.unreported) -> None:
        try:
            self.writer.create(name, content, report)
        except AlreadyThereError:
            raise AlreadyThereError(f"{self.name}/{name} already exists, so another run wrote it first; nothing of this run is kept. Run it again") from None

    def replace(self, name: str, content: bytes) -> None:
        self.writer.replace(name, content)


class RemoteStore:
    def __init__(self, remote: Remote) -> None:
        self.remote = remote

    @cached_property
    def names(self) -> list[str]:
        files = self.remote.files()
        if found := strangers(files):
            raise RemoteError(f"{self.remote.name} holds files that do not belong to a catalog: {', '.join(found)}")
        return sorted(name for name in files if name != STATE)

    def shown(self, name: str = "") -> str:
        return f"{self.remote.name}/{name}".rstrip("/")

    def held(self) -> Held:
        return held_of(self.remote.key_columns(name) for name in self.names)

    def daily_name(self, day: date) -> str:
        return next_daily_name(day, self.names)

    def add(self, name: str, records: Sequence[Record]) -> None:
        if not is_data_name(name):
            raise RemoteError(f"{name} is not a name the catalog gives a data file")
        self.remote.create(name, parquet_bytes(records))

    def write_state(self, state: Mapping[str, Any]) -> None:
        self.remote.replace(STATE, state_text(state).encode())


def open_remote(bucket: str, variables: Mapping[str, str], now: Callable[[], datetime], send: Send = web.send) -> Remote:
    endpoint = variables.get(ENDPOINT, "")
    name = f"{bucket}/{VERSION}"
    if urlsplit(endpoint).scheme == FOLDER_SCHEME:
        root = f"{unquote(urlsplit(endpoint).path).rstrip('/')}/{name}"
        return Remote(fs.LocalFileSystem(), root, name, FolderWriter(Path(root)))
    missing = [variable for variable in (ENDPOINT, ACCESS_KEY_ID, SECRET_ACCESS_KEY) if not variables.get(variable)]
    if missing:
        raise RemoteError(f"the remote catalog needs the environment variables {', '.join(missing)}")
    credentials = Credentials(variables[ACCESS_KEY_ID], variables[SECRET_ACCESS_KEY], REGION)
    remote = fs.S3FileSystem(access_key=credentials.key_id, secret_key=credentials.secret, endpoint_override=endpoint, region=REGION)
    return Remote(remote, name, name, S3Writer(endpoint, name, credentials, now, send))
