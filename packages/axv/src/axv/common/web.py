import base64
import http.client
import io
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from email.message import Message
from urllib.parse import SplitResult, unquote, urlsplit

from axv.common.errors import AxvError

USER_AGENT = "axv/0.1"
TIMEOUT = 120.0
OK = 200
PIECE = 1 << 16


class WebError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Reply:
    url: str
    status: int
    body: bytes = b""
    headers: Message = field(default_factory=Message)
    reason: str = ""
    waited: float = 0.0


Get = Callable[[str], Reply]
Fetch = Callable[[str, float], Reply]


UNANSWERED = (ConnectionResetError, BrokenPipeError)
CONNECTIONS = {"http": http.client.HTTPConnection, "https": http.client.HTTPSConnection}


class StaleError(Exception):
    pass


@dataclass(frozen=True, slots=True)
class Allowance:
    start: float
    seconds: float


class LateError(Exception):
    def __init__(self, waited: float, *, answering: bool) -> None:
        super().__init__(waited, answering)
        self.waited = waited
        self.answering = answering


@dataclass(frozen=True, slots=True)
class Route:
    host: str
    target: str
    headers: Mapping[str, str] = field(default_factory=dict[str, str])
    tunnel: str | None = None
    proxy: str | None = None

    @property
    def via(self) -> str:
        return f" through the proxy {self.proxy}" if self.proxy else ""

    def opened(self, scheme: str) -> http.client.HTTPConnection:
        connection = CONNECTIONS[scheme](self.host)
        if self.tunnel is not None:
            connection.set_tunnel(self.tunnel, headers=dict(self.headers))
        return connection

    @property
    def sent(self) -> dict[str, str]:
        return {"User-Agent": USER_AGENT, **({} if self.tunnel else self.headers)}


def route_of(parts: SplitResult) -> Route:
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    proxy = urllib.request.getproxies().get(parts.scheme)
    if not proxy or urllib.request.proxy_bypass(parts.netloc):
        return Route(parts.netloc, target)
    through = urlsplit(proxy if "://" in proxy else f"//{proxy}")
    host = through.netloc.rpartition("@")[2]
    credentials = f"{unquote(through.username)}:{unquote(through.password)}" if through.username and through.password else None
    headers = {} if credentials is None else {"Proxy-Authorization": f"Basic {base64.b64encode(credentials.encode()).decode('ascii')}"}
    if parts.scheme == "https":
        return Route(host, target, headers, tunnel=parts.netloc, proxy=host)
    return Route(host, parts.geturl(), headers, proxy=host)


class Connections:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.open: dict[tuple[str, str], http.client.HTTPConnection] = {}
        self.clock = clock

    def get(self, url: str, seconds: float) -> Reply:
        parts = urlsplit(url)
        place = (parts.scheme, parts.netloc)
        route = route_of(parts)
        kept = self.open.pop(place, None)
        allowed = Allowance(self.clock(), seconds)
        try:
            if kept is not None:
                try:
                    return self.asked(place, kept, route, url, allowed)
                except StaleError:
                    pass
            return self.asked(place, route.opened(parts.scheme), route, url, allowed)
        except LateError as error:
            raise WebError(late(parts.hostname, route, error, seconds)) from None
        except StaleError as error:
            raise WebError(f"{parts.hostname} closed the connection{route.via} without answering: {error.__cause__!r}") from None
        except http.client.HTTPException as error:
            raise WebError(f"the answer of {parts.hostname}{route.via} broke off: {error!r}") from None
        except OSError as error:
            raise WebError(f"{parts.hostname} could not be reached{route.via}: {error}") from None

    def asked(self, place: tuple[str, str], connection: http.client.HTTPConnection, route: Route, url: str, allowed: Allowance) -> Reply:
        try:
            self.limit(connection, allowed)
            try:
                connection.request("GET", route.target, headers=route.sent)
                response = self.waited_for(connection.getresponse, connection, allowed, answering=False)
            except UNANSWERED as error:
                raise StaleError from error
            body = self.body_of(response, connection, allowed)
        except BaseException:
            connection.close()
            raise
        if response.will_close:
            connection.close()
        else:
            self.open[place] = connection
        return Reply(url, response.status, body, response.headers, response.reason, self.clock() - allowed.start)

    def body_of(self, response: http.client.HTTPResponse, connection: http.client.HTTPConnection, allowed: Allowance) -> bytes:
        pieces: list[bytes] = []
        while piece := self.waited_for(lambda: response.read1(PIECE), connection, allowed, answering=True):
            pieces.append(piece)
        return b"".join(pieces)

    def waited_for[T](self, step: Callable[[], T], connection: http.client.HTTPConnection, allowed: Allowance, *, answering: bool) -> T:
        self.limit(connection, allowed, answering=answering)
        try:
            return step()
        except TimeoutError:
            raise LateError(self.clock() - allowed.start, answering=answering) from None

    def limit(self, connection: http.client.HTTPConnection, allowed: Allowance, *, answering: bool = False) -> None:
        left = allowed.start + allowed.seconds - self.clock()
        if left <= 0:
            raise LateError(self.clock() - allowed.start, answering=answering)
        connection.timeout = left
        if connection.sock is not None:
            connection.sock.settimeout(left)


def late(host: str | None, route: Route, error: LateError, timeout: float) -> str:
    if error.answering:
        return f"{host}{route.via} had not finished answering {error.waited:.1f} seconds after being asked; a request may take at most {timeout:g} seconds"
    return f"{host}{route.via} sent no answer in the {error.waited:.1f} seconds after being asked; a request may take at most {timeout:g} seconds"


def content_of(reply: Reply) -> bytes:
    if reply.status != OK:
        raise WebError(f"{urlsplit(reply.url).hostname} answered {described(reply)}; nothing more is requested in this run")
    return reply.body


def described(reply: Reply) -> str:
    answer = f"{reply.status} {reply.reason}".rstrip()
    after = f" after {reply.waited:.1f} seconds" if reply.waited else ""
    later = reply.headers.get("Retry-After")
    asking = f", with Retry-After: {later}" if later is not None else ""
    return answer + after + asking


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
