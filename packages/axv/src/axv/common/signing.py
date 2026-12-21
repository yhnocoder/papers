import hmac
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import reduce
from hashlib import sha256
from urllib.parse import urlsplit

ALGORITHM = "AWS4-HMAC-SHA256"
TERMINATOR = "aws4_request"
SERVICE = "s3"


@dataclass(frozen=True, slots=True)
class Credentials:
    key_id: str
    secret: str
    region: str


@dataclass(frozen=True, slots=True)
class Message:
    method: str
    url: str
    headers: Mapping[str, str]
    content: bytes


def signed(message: Message, credentials: Credentials, moment: datetime) -> dict[str, str]:
    split = urlsplit(message.url)
    stamp = moment.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")
    digest = sha256(message.content).hexdigest()
    sending = {name.lower(): value.strip() for name, value in message.headers.items()} | {
        "host": split.netloc,
        "x-amz-content-sha256": digest,
        "x-amz-date": stamp,
    }
    names = ";".join(sorted(sending))
    query = "&".join(sorted(split.query.split("&"))) if split.query else ""
    canonical = "\n".join([message.method, split.path or "/", query, "".join(f"{name}:{sending[name]}\n" for name in sorted(sending)), names, digest])
    scope = f"{stamp[:8]}/{credentials.region}/{SERVICE}/{TERMINATOR}"
    to_sign = "\n".join([ALGORITHM, stamp, scope, sha256(canonical.encode()).hexdigest()])
    parts = (stamp[:8], credentials.region, SERVICE, TERMINATOR)
    key = reduce(lambda key, part: hmac.new(key, part.encode(), sha256).digest(), parts, f"AWS4{credentials.secret}".encode())
    signature = hmac.new(key, to_sign.encode(), sha256).hexdigest()
    return sending | {"authorization": f"{ALGORITHM} Credential={credentials.key_id}/{scope},SignedHeaders={names},Signature={signature}"}
