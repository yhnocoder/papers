import gzip
import os
import re
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import TYPE_CHECKING

from ..config import settings
from .network import download
from .text import SOURCES, Source

if TYPE_CHECKING:
    from .paper import Paper


class PaperUnavailable(FileNotFoundError):
    pass


def valid(path: Path, source: Source) -> bool:
    if not path.is_file():
        return False
    if source == "pdf":
        with path.open("rb") as file:
            if not file.read(8).startswith(b"%PDF-"):
                return False
            file.seek(max(0, path.stat().st_size - 4096))
            return b"%%EOF" in file.read()
    content = path.read_bytes()
    if b"</html>" not in content[-4096:].lower():
        return False
    classes = {c for names in re.findall(rb"""class=["']([^"']*)["']""", content) for c in names.split()}
    return b"ltx_document" in classes and (b"ltx_cite" not in classes or b"ltx_bibliography" in classes)


def pool(name: str, source: Source) -> bytes | None:
    if not os.getenv("AXV_POOL_S3_ACCESS_KEY_ID"):
        return None
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    client = boto3.client(
        "s3",
        endpoint_url=os.environ["AXV_S3_ENDPOINT"],
        region_name="auto",
        aws_access_key_id=os.environ["AXV_POOL_S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AXV_POOL_S3_SECRET_ACCESS_KEY"],
        config=Config(retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}),
    )
    filename = "arxiv.html.gz" if source == "html" else "arxiv.pdf"
    with closing(client):
        try:
            result = client.get_object(Bucket=settings()["pipeline"]["remote"]["pool"], Key=f"papers/{name}/{filename}")
        except ClientError as error:
            if error.response["Error"]["Code"] == "NoSuchKey":
                return None
            raise
        with closing(result["Body"]) as body:
            data = body.read()
    return gzip.decompress(data) if source == "html" else data


def arxiv(name: str, source: Source) -> bytes | None:
    return download(f"{source}/{name}")


def save(path: Path, source: Source, content: bytes) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete_on_close=False) as tmp:
        tmp.write(content)
        tmp.close()
        candidate = Path(tmp.name)
        if not valid(candidate, source):
            return False
        candidate.replace(path)
    return True


@dataclass(frozen=True)
class Fetched:
    source: Source
    origin: str


def local(paper: "Paper", source: Source | None) -> Source | None:
    choices = SOURCES if source is None else (source,)
    return next((choice for choice in choices if valid(paper.path(choice), choice)), None)


def fetch(paper: "Paper", source: Source | None, *, refresh: bool) -> Fetched:
    choices = SOURCES if source is None else (source,)
    if not refresh and (cached := local(paper, source)):
        return Fetched(cached, "local")
    target = f"{paper.name} ({' or '.join(choices)})"
    if os.getenv("AXV2_OFFLINE") == "1":
        raise PaperUnavailable(f"Offline, cannot fetch {target}")
    for provider in (arxiv,) if refresh else (pool, arxiv):
        for choice in choices:
            path = paper.path(choice)
            content = provider(paper.name, choice)
            if content and save(path, choice, content):
                return Fetched(choice, "R2" if provider is pool else "arXiv")
    raise PaperUnavailable(f"No usable original for {target}")
