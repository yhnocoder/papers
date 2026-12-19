import re
from functools import cache
from pathlib import Path

from support.boundary import unprepared
from support.edits import edited, edited_by_pattern

from axv.common.web import Reply

FOLDER = Path(__file__).parent.parent / "fixtures" / "oai"
SERVED = FOLDER / "page.xml"
FIRST_PAGE = FOLDER / "first-page-trimmed-to-3-records.xml"
NO_RECORDS = FOLDER / "no-records-match.xml"
BAD_TOKEN = FOLDER / "bad-resumption-token.xml"
LAST = "<resumptionToken/>"
LISTED = r"(?s)<ListRecords>.*</ListRecords>"
RECORD = re.compile(r"<record>.*?</record>", re.DOTALL)


@cache
def served() -> str:
    return SERVED.read_text(encoding="utf-8")


def record(identifier: str) -> str:
    (found,) = [each for each in RECORD.findall(served()) if f"<identifier>oai:arXiv.org:{identifier}</identifier>" in each]
    return found


def resumption() -> str:
    (element,) = re.findall(r"<resumptionToken [^>]*>[^<]*</resumptionToken>", FIRST_PAGE.read_text(encoding="utf-8"))
    return element


def token_of_the_first_page() -> str:
    (token,) = re.findall(r">([^<]+)</resumptionToken>", resumption())
    return token


def error_told(path: Path) -> tuple[str, str]:
    ((code, told),) = re.findall(r"<error code='([^']+)'>([^<]*)</error>", path.read_text(encoding="utf-8"))
    return code, told


def page(*records: str, following: str = LAST) -> bytes:
    listed = f"<ListRecords>{''.join(records)}{following}</ListRecords>"
    return edited_by_pattern(served(), LISTED, lambda _match: listed).encode()


def without_records() -> bytes:
    return edited_by_pattern(served(), LISTED, lambda _match: "").encode()


def deleted(identifier: str) -> str:
    gone = edited(record(identifier), "<header>", '<header status="deleted">')
    return edited_by_pattern(gone, r"(?s)\s*<metadata>.*</metadata>", "")


def renamed(identifier: str, new: str) -> str:
    return edited(record(identifier), identifier, new)


class Oai:
    def __init__(self, responses):
        self.waiting = list(responses)
        self.requests = []
        self.allowed = {}

    def fetch(self, url, seconds):
        self.requests.append(url)
        self.allowed[url] = seconds
        if not self.waiting:
            raise unprepared(f"arXiv was asked for {url} after every prepared answer was used")
        answer = self.waiting.pop(0)
        return answer if isinstance(answer, Reply) else Reply(url, 200, answer)
