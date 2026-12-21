import gzip
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

from axv.common.progress import Report, count_bar
from axv.common.storage import ONLY_IF_ABSENT, Bucket, etag_of, only_if

NEW = "new"
REPLACE = "replace"
DELETE = "delete"


@dataclass(frozen=True, slots=True)
class Action:
    bucket: Bucket
    key: str
    kind: str
    content: bytes = b""
    condition: Mapping[str, str] | None = None

    def done(self) -> None:
        if self.kind == DELETE:
            self.bucket.delete(self.key)
        else:
            self.bucket.put(self.key, self.content, self.condition or {})

    def shown(self) -> dict[str, str]:
        return {"bucket": self.bucket.name, "key": self.key, "action": self.kind}


WORKERS = 16


@dataclass(frozen=True, slots=True)
class Context:
    papers: Path
    cache: Path
    stderr: TextIO


@dataclass(frozen=True, slots=True)
class Uploads:
    before: Sequence[Action] = ()
    after: Sequence[Sequence[Action]] = ()


def at_once[Item, Answer](work: Callable[[Item], Answer], items: Sequence[Item], report: Report) -> list[Answer]:
    answers: list[Answer] = []
    with ThreadPoolExecutor(WORKERS) as pool:
        for future in [pool.submit(work, item) for item in items]:
            answers.append(future.result())
            report(len(answers), len(items))
    return answers


def once(bucket: Bucket, key: str, content: bytes) -> list[Action]:
    return [] if bucket.has(key) else [Action(bucket, key, NEW, content, ONLY_IF_ABSENT)]


def each_once(bucket: Bucket, held: Mapping[str, bytes], stderr: TextIO, label: str) -> list[Action]:
    with count_bar(stderr, label) as report:
        absent = at_once(lambda key: not bucket.has(key), list(held), report)
    return [Action(bucket, key, NEW, content, ONLY_IF_ABSENT) for (key, content), lacking in zip(held.items(), absent, strict=True) if lacking]


def refreshed(bucket: Bucket, key: str, content: bytes, held: Mapping[str, str]) -> list[Action]:
    if held.get(key) == etag_of(content):
        return []
    if key in held:
        return [Action(bucket, key, REPLACE, content, only_if(held[key]))]
    return [Action(bucket, key, NEW, content, ONLY_IF_ABSENT)]


def gone(bucket: Bucket, keys: Sequence[str]) -> list[Action]:
    return [Action(bucket, key, DELETE) for key in keys]


def zipped(content: bytes) -> bytes:
    return gzip.compress(content, mtime=0)
