import http.client
import io
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.message import Message
from urllib.parse import urlsplit

from axv.errors import AxvError

USER_AGENT = "axv/0.1"
TIMEOUT = 120.0
OK = 200


class WebError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Reply:
    url: str
    status: int
    body: bytes = b""
    headers: Message = field(default_factory=Message)


Get = Callable[[str], Reply]


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_arguments: object, **_options: object) -> None:
        return None


OPENER = urllib.request.build_opener(NoRedirects)


def get(url: str) -> Reply:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with OPENER.open(request, timeout=TIMEOUT) as response:
            return Reply(url, response.status, response.read(), response.headers)
    except urllib.error.HTTPError as error:
        with error:
            return Reply(url, error.code, b"", error.headers)
    except http.client.HTTPException as error:
        raise WebError(f"the answer of {urlsplit(url).hostname} broke off: {error!r}") from None
    except OSError as error:
        raise WebError(f"{urlsplit(url).hostname} could not be reached: {getattr(error, 'reason', error)}") from None


def content_of(reply: Reply) -> bytes:
    if reply.status != OK:
        raise WebError(f"{urlsplit(reply.url).hostname} answered {reply.status}; nothing more is requested in this run")
    return reply.body


class Counted(io.BytesIO):
    def __init__(self, content: bytes, report: Callable[[int], None]) -> None:
        super().__init__(content)
        self.report = report

    def read(self, size: int | None = -1) -> bytes:
        piece = super().read(size)
        self.report(len(piece))
        return piece


def unreported(_amount: int) -> None:
    return None


def send(method: str, url: str, headers: Mapping[str, str], content: bytes | None, report: Callable[[int], None] = unreported) -> tuple[int, bytes]:
    sending = {"User-Agent": USER_AGENT, **headers} | ({} if content is None else {"Content-Length": str(len(content))})
    body = None if content is None else Counted(content, report)
    request = urllib.request.Request(url, data=body, headers=sending, method=method)  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except http.client.HTTPException as error:
        raise WebError(f"the answer of {urlsplit(url).hostname} broke off: {error!r}") from None
