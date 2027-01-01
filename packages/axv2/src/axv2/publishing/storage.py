import os
import sqlite3
from contextlib import closing
from functools import cached_property
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Protocol

from ..config import library_dir
from ..glossary.store import connection, schema_sql

type Row = dict[str, Any]
type Statement = tuple[str, list[str | None]]


class Storage(Protocol):
    def batch(self, statements: list[Statement]) -> list[list[Row]]: ...
    def put(self, key: str, body: bytes, content_type: str) -> bool: ...
    def get(self, key: str) -> bytes: ...
    def keys(self, prefix: str) -> set[str]: ...


def ensure_schema(storage: Storage) -> None:
    if isinstance(storage, Local):
        with connection(storage.db, write=True):
            return
    tables = storage.batch([("SELECT name FROM sqlite_master WHERE type='table'", [])])[0]
    present = {row["name"] for row in tables}
    if "publications" not in present:
        raise RuntimeError("Apply LIBRARY migrations before publishing to D1")
    if "paper_terms" not in present:
        storage.batch([(sql, []) for sql in schema_sql(published=True)])


class Local:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(exist_ok=True, parents=True)
        self.db = root / "library.sqlite"

    def batch(self, statements: list[Statement]) -> list[list[Row]]:
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                db.execute("BEGIN IMMEDIATE")
                return [[dict(row) for row in db.execute(sql, params)] for sql, params in statements]

    def get(self, key: str) -> bytes:
        return (self.root / "objects" / key).read_bytes()

    def keys(self, prefix: str) -> set[str]:
        root = self.root / "objects"
        return {p.relative_to(root).as_posix() for p in (root / prefix).rglob("*") if p.is_file()}

    def put(self, key: str, body: bytes, content_type: str) -> bool:
        path = self.root / "objects" / key
        path.parent.mkdir(exist_ok=True, parents=True)
        if path.is_file():
            return False
        with NamedTemporaryFile(dir=path.parent) as tmp:
            tmp.write(body)
            tmp.flush()
            try:
                path.hardlink_to(tmp.name)
            except FileExistsError:
                return False
        return True


def required(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Missing {name} for Cloudflare publishing. For local publishing unset AXV2_D1_DATABASE_ID.")
    return value


class Cloudflare:
    def __init__(self):
        if os.environ.get("AXV2_OFFLINE") == "1":
            raise RuntimeError("Cloudflare disabled in offline mode")
        self.account = required("CLOUDFLARE_ACCOUNT_ID")
        database = required("AXV2_D1_DATABASE_ID")
        self.url = f"https://api.cloudflare.com/client/v4/accounts/{self.account}/d1/database/{database}/query"
        self.token = required("CLOUDFLARE_API_TOKEN")

    def batch(self, statements: list[Statement]) -> list[list[Row]]:
        import httpx

        queries = [{"sql": sql, "params": params} for sql, params in statements]
        response = httpx.post(
            self.url, headers={"Authorization": f"Bearer {self.token}"}, json={"batch": queries}, timeout=45
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("success") or len(data["result"]) != len(queries):
            raise RuntimeError(f"D1 batch failed: {data.get('errors')}")
        result = []
        for row in data["result"]:
            if not row.get("success"):
                raise RuntimeError(f"D1 statement failed: {row.get('error')}")
            result.append(row.get("results", []))
        return result

    @cached_property
    def client(self):
        import boto3
        from botocore.config import Config

        return boto3.client(
            "s3",
            region_name="auto",
            endpoint_url=f"https://{self.account}.r2.cloudflarestorage.com",
            aws_access_key_id=required("AXV2_R2_ACCESS_KEY_ID"),
            aws_secret_access_key=required("AXV2_R2_SECRET_ACCESS_KEY"),
            config=Config(retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}),
        )

    def get(self, key: str) -> bytes:
        result = self.client.get_object(Bucket=required("AXV2_R2_BUCKET"), Key=key)
        with closing(result["Body"]) as body:
            return body.read()

    def keys(self, prefix: str) -> set[str]:
        pages = self.client.get_paginator("list_objects_v2").paginate(Bucket=required("AXV2_R2_BUCKET"), Prefix=prefix)
        return {item["Key"] for page in pages for item in page.get("Contents", [])}

    def put(self, key: str, body: bytes, content_type: str) -> bool:
        from botocore.exceptions import ClientError

        bucket = required("AXV2_R2_BUCKET")
        try:
            self.client.head_object(Bucket=bucket, Key=key)
            return False
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 404:
                raise
        try:
            self.client.put_object(Bucket=bucket, Key=key, Body=body, ContentType=content_type, IfNoneMatch="*")
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
            return False
        return True


def remote_enabled() -> bool:
    return bool(os.getenv("AXV2_D1_DATABASE_ID")) and not (os.getenv("AXV_LIBRARY") or os.getenv("AXV2_OFFLINE") == "1")


def target(local: Path | str | None = None) -> Storage:
    if local is not None:
        return Local(Path(local).expanduser().resolve())
    return Cloudflare() if remote_enabled() else Local(library_dir())
