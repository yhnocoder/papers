from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlencode
from xml.etree import ElementTree as ET

from axv.catalog.config import Scope
from axv.catalog.raw import UNREADABLE, record_of
from axv.catalog.record import Record
from axv.catalog.text import one_line
from axv.common.errors import AxvError
from axv.common.pacing import Site
from axv.common.web import Get, content_of

OAI = "{http://www.openarchives.org/OAI/2.0/}"
RAW = "{http://arxiv.org/OAI/arXivRaw/}"
DOCUMENT = OAI + "OAI-PMH"
NOTHING_MATCHES = "noRecordsMatch"
DELETED = "deleted"
IDENTIFIER_PREFIX = "oai:arXiv.org:"
PAGE_TAKES = 7.0
REST = 3.0
OAI_SITE = Site("oaipmh.arxiv.org", PAGE_TAKES + REST)
ENDPOINT = f"https://{OAI_SITE.host}/oai"
FORMAT = "arXivRaw"
LIST = "ListRecords"
COMPUTER_SCIENCE = "cs"


class OaiError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Page:
    seen: int
    deleted: int
    records: list[Record]
    invalid: dict[str, list[str]]
    token: str | None


def pages(start: date, scope: Scope, get: Get) -> Iterator[Page]:
    url = listing(start, scope)
    while True:
        page = read_page(content_of(get(url)), scope)
        yield page
        if page.token is None:
            return
        url = resumed(page.token)


def listing(start: date, scope: Scope) -> str:
    narrowed = requested_set(scope)
    return address(("verb", LIST), ("metadataPrefix", FORMAT), *([("set", narrowed)] if narrowed else []), ("from", start.isoformat()))


def resumed(token: str) -> str:
    return address(("verb", LIST), ("resumptionToken", token))


def address(*query: tuple[str, str]) -> str:
    return f"{ENDPOINT}?{urlencode(query)}"


def requested_set(scope: Scope) -> str | None:
    inside = all(category.startswith(COMPUTER_SCIENCE + ".") for category in scope.categories)
    return COMPUTER_SCIENCE if inside else None


def read_page(content: bytes, scope: Scope) -> Page:
    listed = listed_records(content)
    seen = deleted = 0
    records: list[Record] = []
    invalid: dict[str, list[str]] = {}
    for element in [] if listed is None else listed.findall(OAI + "record"):
        seen += 1
        header = element.find(OAI + "header")
        name = f"record {seen} of the page" if header is None else one_line(header.findtext(OAI + "identifier")).removeprefix(IDENTIFIER_PREFIX)
        if header is not None and header.get("status") == DELETED:
            deleted += 1
            continue
        try:
            record = record_from(element, scope)
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid[name] = [UNREADABLE]
            continue
        if record is None:
            continue
        problems = record.problems()
        if problems:
            invalid[f"{record.id}v{record.version}"] = problems
        else:
            records.append(record)
    token = None if listed is None else one_line(listed.findtext(OAI + "resumptionToken")) or None
    return Page(seen, deleted, records, invalid, token)


def listed_records(content: bytes) -> ET.Element | None:
    try:
        root = ET.fromstring(content)  # noqa: S314
    except ET.ParseError as error:
        raise OaiError(f"the response is not XML: {error}") from None
    if root.tag != DOCUMENT:
        raise OaiError("the response is not an OAI-PMH document")
    errors = root.findall(OAI + "error")
    refusals = [f"{error.get('code')}: {one_line(error.text)}" for error in errors if error.get("code") != NOTHING_MATCHES]
    if refusals:
        raise OaiError("the server refused the request; " + "; ".join(refusals))
    listed = root.find(OAI + "ListRecords")
    if listed is None and not errors:
        raise OaiError("the response holds neither records nor an error")
    return listed


def record_from(element: ET.Element, scope: Scope) -> Record | None:
    raw = element.find(f"{OAI}metadata/{RAW}arXivRaw")
    if raw is None:
        raise ValueError
    fields = {child.tag.removeprefix(RAW): child.text for child in raw}
    if not one_line(fields["id"]):
        raise ValueError
    versions = [(listed.get("version") or "", listed.findtext(RAW + "date") or "") for listed in raw.findall(RAW + "version")]
    return record_of(fields, versions, element.findtext(f"{OAI}header/{OAI}datestamp") or "", scope, "oai")
