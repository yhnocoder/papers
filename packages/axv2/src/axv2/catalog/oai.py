import os
from collections.abc import Iterable, Iterator
from datetime import UTC, date, datetime
from pathlib import Path
from time import monotonic, sleep
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

import httpx

from .records import Row, one_line, record_of
from .store import Scope

OAI = "{http://www.openarchives.org/OAI/2.0/}"
RAW = "{http://arxiv.org/OAI/arXivRaw/}"
ENDPOINT = "https://oaipmh.arxiv.org/oai"


def pages(
    start: date, scope: Scope, saved: Iterable[bytes | Path] | None, archive: Path | None
) -> Iterator[tuple[date, list[ET.Element]]]:
    params = {"verb": "ListRecords", "metadataPrefix": "arXivRaw", "from": start.isoformat()}
    if all(c.startswith("cs.") for c in scope.categories):
        params["set"] = "cs"
    replay = iter(saved) if saved is not None else None
    if replay is None:
        if os.getenv("AXV2_OFFLINE") == "1":
            raise RuntimeError("Offline mode requires saved OAI pages")
        if archive is None:
            raise ValueError("Missing OAI archive directory")
        archive.mkdir(parents=True, exist_ok=False)
    next_request = 0
    tokens = set()
    number = 0
    while True:
        number += 1
        if replay is not None:
            item = next(replay, None)
            if item is None:
                raise ValueError(f"Missing saved OAI page {number}")
            content = item.read_bytes() if isinstance(item, Path) else item
        else:
            assert archive is not None
            sleep(max(0, next_request - monotonic()))
            next_request = monotonic() + 10
            response = httpx.get(ENDPOINT + "?" + urlencode(params), timeout=90)
            content = response.content
            (archive / f"{number:05}.xml").write_bytes(content)
            response.raise_for_status()
        doc = ET.fromstring(content)
        if doc.tag != OAI + "OAI-PMH":
            raise ValueError("Expected OAI-PMH XML")
        stamp = datetime.fromisoformat(doc.findtext(OAI + "responseDate") or "")
        if stamp.tzinfo is None:
            raise ValueError("Missing OAI timezone")
        for error in doc.findall(OAI + "error"):
            if error.get("code") != "noRecordsMatch":
                raise ValueError(f"{error.get('code')}: {one_line(error.text)}")
        listing = doc.find(OAI + "ListRecords")
        if listing is None and doc.find(OAI + "error") is None:
            raise ValueError("Missing OAI ListRecords")
        yield stamp.astimezone(UTC).date(), doc.findall(f"{OAI}ListRecords/{OAI}record")
        token = one_line(doc.findtext(f"{OAI}ListRecords/{OAI}resumptionToken"))
        if not token:
            if replay is not None and next(replay, None) is not None:
                raise ValueError("Unexpected extra OAI response")
            return
        if token in tokens:
            raise ValueError("Repeated OAI resumption token")
        tokens.add(token)
        params = {"verb": "ListRecords", "resumptionToken": token}


def deleted(element: ET.Element) -> bool:
    header = element.find(OAI + "header")
    return header is not None and header.get("status") == "deleted"


def record_from(element: ET.Element, scope: Scope) -> Row | None:
    raw = element.find(f"{OAI}metadata/{RAW}arXivRaw")
    if raw is None:
        raise ValueError("Missing arXivRaw metadata")
    fields = {child.tag.removeprefix(RAW): child.text for child in raw}
    versions = [(v.get("version") or "", v.findtext(RAW + "date") or "") for v in raw.findall(RAW + "version")]
    return record_of(fields, versions, element.findtext(f"{OAI}header/{OAI}datestamp") or "", scope, "oai")
