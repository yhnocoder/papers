import os
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import boto3
import pyarrow.parquet as pq
from botocore.config import Config
from botocore.exceptions import ClientError
from pyarrow.fs import AwsStandardS3RetryStrategy, S3FileSystem

from .config import VERSION, settings
from .store import Manifest, Part


def credential(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ValueError(f"Missing {name}")
    return value


def write_credentials() -> tuple[str, str]:
    return credential("AXV2_CATALOG_WRITE_ACCESS_KEY_ID"), credential("AXV2_CATALOG_WRITE_SECRET_ACCESS_KEY")


class Remote:
    def __init__(self, *, write: bool = False):
        if os.getenv("AXV2_OFFLINE") == "1":
            raise RuntimeError("R2 disabled in offline mode")
        self.writable = write
        self.endpoint = credential("AXV_CATALOG_S3_ENDPOINT").rstrip("/")
        self.bucket = settings()["remote"]["bucket"]
        self.key, self.secret = (
            write_credentials()
            if write
            else (credential("AXV_CATALOG_S3_ACCESS_KEY_ID"), credential("AXV_CATALOG_S3_SECRET_ACCESS_KEY"))
        )
        self.client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            region_name="auto",
            aws_access_key_id=self.key,
            aws_secret_access_key=self.secret,
            config=Config(retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}),
        )

    def manifest(self) -> tuple[Manifest, str] | None:
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=f"{VERSION}/catalog.json")
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise
        with closing(result["Body"]) as body:
            return Manifest.model_validate_json(body.read()), result["ETag"]

    def current(self) -> tuple[Manifest, str]:
        current = self.manifest()
        if current is None:
            raise FileNotFoundError(f"No catalog.json in {self.bucket}/{VERSION}")
        return current

    def index(self, manifest: Manifest) -> dict[str, set[int]]:
        endpoint = urlsplit(self.endpoint)
        fs = S3FileSystem(
            access_key=self.key,
            secret_key=self.secret,
            region="auto",
            scheme=endpoint.scheme,
            endpoint_override=endpoint.netloc,
            retry_strategy=AwsStandardS3RetryStrategy(max_attempts=1),
        )
        known = {}
        for part in manifest.files:
            path = f"{self.bucket}/{VERSION}/{part.path}"
            table = pq.read_table(path, filesystem=fs, columns=["id", "version"], pre_buffer=False)
            for identifier, version in zip(table["id"].to_pylist(), table["version"].to_pylist(), strict=True):
                known.setdefault(identifier, set()).add(version)
        return known

    def download(self, part: Part, path: Path):
        body = self.client.get_object(Bucket=self.bucket, Key=f"{VERSION}/{part.path}")["Body"]
        with closing(body), path.open("wb") as output:
            for chunk in body.iter_chunks(1024 * 1024):
                output.write(chunk)

    def upload(self, part: Part, path: Path):
        if not self.writable:
            raise PermissionError("Read-only catalog client")
        key = f"{VERSION}/{part.path}"
        try:
            with path.open("rb") as body:
                self.client.put_object(
                    Bucket=self.bucket, Key=key, Body=body, IfNoneMatch="*", Metadata={"sha256": part.sha256}
                )
        except ClientError as error:
            if error.response["ResponseMetadata"]["HTTPStatusCode"] != 412:
                raise
            existing = self.client.head_object(Bucket=self.bucket, Key=key)
            if existing["ContentLength"] != part.bytes or existing["Metadata"].get("sha256") != part.sha256:
                raise ValueError(f"Different object already exists at {key}") from error

    def commit(self, manifest: Manifest, etag: str | None):
        if not self.writable:
            raise PermissionError("Read-only catalog client")
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        self.client.put_object(
            Bucket=self.bucket,
            Key=f"{VERSION}/catalog.json",
            Body=manifest.model_dump_json().encode(),
            ContentType="application/json",
            **condition,
        )
