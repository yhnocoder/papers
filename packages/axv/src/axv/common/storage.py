import hashlib
import mimetypes
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import quote
from xml.etree import ElementTree as ET

from axv.common import web
from axv.common.errors import AxvError
from axv.common.signing import Credentials, Message, signed

REGION = "auto"
OCTETS = "application/octet-stream"
ONLY_IF_ABSENT = {"if-none-match": "*"}
CONFLICTS = frozenset({409, 412})
NOT_FOUND = 404
SUCCESS = range(200, 300)
ERROR_CODE = re.compile(rb"<Code>([A-Za-z]+)</Code>")
UNRESERVED = "-_.~"

Report = Callable[[int], None]
Send = Callable[[str, str, Mapping[str, str], bytes | None, Report], tuple[int, bytes]]


class StorageError(AxvError):
    pass


class ConflictError(StorageError):
    pass


def only_if(etag: str) -> dict[str, str]:
    return {"if-match": f'"{etag}"'}


def etag_of(content: bytes) -> str:
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


def content_type(key: str) -> str:
    return mimetypes.guess_type(key)[0] or OCTETS


def answered(status: int, answer: bytes) -> str:
    code = ERROR_CODE.search(answer)
    return f"{status}{' ' + code[1].decode() if code else ''}"


@dataclass(frozen=True, slots=True)
class Storage:
    endpoint: str
    credentials: Credentials
    now: Callable[[], datetime]
    send: Send = web.send

    def asked(self, method: str, path: str, query: Mapping[str, str] | None = None, headers: Mapping[str, str] | None = None) -> tuple[int, bytes]:
        url = self.url(path, query or {})
        return self.send(method, url, signed(Message(method, url, headers or {}, b""), self.credentials, self.now()), None, web.unreported)

    def put(self, path: str, content: bytes, condition: Mapping[str, str], report: Report = web.unreported) -> tuple[int, bytes]:
        url = self.url(path, {})
        headers = {"content-type": content_type(path), **condition}
        return self.send("PUT", url, signed(Message("PUT", url, headers, content), self.credentials, self.now()), content, report)

    def url(self, path: str, query: Mapping[str, str]) -> str:
        pairs = "&".join(f"{quote(name, safe=UNRESERVED)}={quote(value, safe=UNRESERVED)}" for name, value in sorted(query.items()))
        return f"{self.endpoint.rstrip('/')}/{quote(path)}" + (f"?{pairs}" if pairs else "")


def storage_of(names: tuple[str, str, str], variables: Mapping[str, str], now: Callable[[], datetime], send: Send = web.send) -> Storage:
    if missing := [name for name in names if not variables.get(name)]:
        raise StorageError(f"the buckets need the environment variables {', '.join(missing)}")
    endpoint, key_id, secret = (variables[name] for name in names)
    return Storage(endpoint, Credentials(key_id, secret, REGION), now, send)


def tag(element: ET.Element) -> str:
    return element.tag.rpartition("}")[2]


def child_text(element: ET.Element, name: str) -> str | None:
    return next((child.text or "" for child in element if tag(child) == name), None)


@dataclass(frozen=True, slots=True)
class Bucket:
    storage: Storage
    name: str

    def keys(self, prefix: str) -> dict[str, str]:
        found: dict[str, str] = {}
        query = {"list-type": "2", "prefix": prefix}
        while True:
            status, answer = self.storage.asked("GET", self.name, query)
            if status not in SUCCESS:
                raise StorageError(f"{self.name}/{prefix} cannot be listed: the storage answered {answered(status, answer)}")
            listing = ET.fromstring(answer)  # noqa: S314
            for entry in (each for each in listing if tag(each) == "Contents"):
                found[child_text(entry, "Key") or ""] = (child_text(entry, "ETag") or "").strip('"')
            token = child_text(listing, "NextContinuationToken")
            if child_text(listing, "IsTruncated") != "true" or not token:
                return found
            query = {**query, "continuation-token": token}

    def get(self, key: str) -> bytes | None:
        status, answer = self.storage.asked("GET", f"{self.name}/{key}")
        if status == NOT_FOUND:
            return None
        if status not in SUCCESS:
            raise StorageError(f"{self.name}/{key} cannot be read: the storage answered {answered(status, answer)}")
        return answer

    def has(self, key: str) -> bool:
        status, answer = self.storage.asked("HEAD", f"{self.name}/{key}")
        if status == NOT_FOUND:
            return False
        if status not in SUCCESS:
            raise StorageError(f"{self.name}/{key} cannot be looked up: the storage answered {answered(status, answer)}")
        return True

    def put(self, key: str, content: bytes, condition: Mapping[str, str]) -> None:
        status, answer = self.storage.put(f"{self.name}/{key}", content, condition)
        if status in CONFLICTS:
            raise ConflictError(f"{self.name}/{key} changed in the bucket while this was written, so it was not written")
        if status not in SUCCESS:
            raise StorageError(f"{self.name}/{key} was not written: the storage answered {answered(status, answer)}")

    def delete(self, key: str) -> None:
        status, answer = self.storage.asked("DELETE", f"{self.name}/{key}")
        if status not in SUCCESS:
            raise StorageError(f"{self.name}/{key} was not deleted: the storage answered {answered(status, answer)}")
