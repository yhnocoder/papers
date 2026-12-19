import base64
import re
import socket
import threading
import time
import urllib.request
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from pathlib import Path

import pytest

from axv.common.web import Connections, Reply, WebError, content_of, send

CONTENT = bytes(range(256)) * 1000


class Storage(BaseHTTPRequestHandler):
    received: list[tuple[str, str, dict[str, str], bytes]]

    def do_PUT(self):
        content = self.rfile.read(int(self.headers["Content-Length"]))
        self.received.append((self.command, self.path, {name.lower(): value for name, value in self.headers.items()}, content))
        refused = self.headers.get("If-None-Match") == "*" and self.path.endswith("/taken")
        answer = b"<Error><Code>PreconditionFailed</Code></Error>" if refused else b""
        self.send_response(412 if refused else 200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def do_GET(self):
        self.received.append((self.command, self.path, {name.lower(): value for name, value in self.headers.items()}, b""))
        if self.path == "/moved":
            self.send_response(302)
            self.send_header("Location", "/page")
            self.end_headers()
            return
        answer = b"the page" if self.path == "/page" else b"no such page"
        self.send_response(200 if self.path == "/page" else 404)
        self.send_header("Content-Length", str(len(answer)))
        self.send_header("Content-Disposition", 'attachment; filename="2606.01234v2.pdf"')
        self.end_headers()
        self.wfile.write(answer)

    def do_HEAD(self):
        self.received.append((self.command, self.path, {name.lower(): value for name, value in self.headers.items()}, b""))
        self.send_response(404)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002, ARG002
        return


WAIT = 10.0


def get(url):
    return Connections().get(url, WAIT)


@pytest.fixture
def storage():
    handler = type("Handler", (Storage,), {"received": []})
    server = HTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", handler.received
    server.shutdown()
    server.server_close()
    thread.join()


def test_sends_the_whole_content_with_its_length_and_headers_and_reports_what_went_out(storage):
    address, received = storage
    reported = []
    answer = send("PUT", f"{address}/bucket/data/new", {"if-none-match": "*", "content-type": "application/octet-stream"}, CONTENT, reported.append)
    [(method, path, headers, content)] = received
    assert answer == (200, b"")
    assert (method, path, content == CONTENT, sum(reported)) == ("PUT", "/bucket/data/new", True, len(CONTENT))
    assert (headers["content-length"], headers["if-none-match"], headers["content-type"]) == (str(len(CONTENT)), "*", "application/octet-stream")
    assert headers["user-agent"] == "axv/0.1"
    assert "transfer-encoding" not in headers


def test_a_refusal_comes_back_as_an_answer_with_its_status_and_content(storage):
    address, _received = storage
    assert send("PUT", f"{address}/bucket/data/taken", {"if-none-match": "*"}, b"content") == (412, b"<Error><Code>PreconditionFailed</Code></Error>")
    assert send("HEAD", f"{address}/bucket/absent", {}, None) == (404, b"")


def test_get_returns_the_status_the_content_and_the_headers(storage):
    address, received = storage
    reply = get(f"{address}/page")
    assert (reply.url, reply.status, reply.body) == (f"{address}/page", 200, b"the page")
    assert reply.headers.get("content-disposition") == 'attachment; filename="2606.01234v2.pdf"'
    assert received[0][2]["user-agent"] == "axv/0.1"
    assert content_of(reply) == b"the page"


def test_get_returns_a_refusal_as_an_answer_with_its_content(storage):
    address, _received = storage
    reply = get(f"{address}/absent")
    assert (reply.status, reply.body) == (404, b"no such page")
    with pytest.raises(WebError, match=r"^127\.0\.0\.1 answered 404 Not Found after \d+\.\d seconds; nothing more is requested in this run$"):
        content_of(reply)


def test_get_does_not_follow_to_another_address(storage):
    address, received = storage
    reply = get(f"{address}/moved")
    assert (reply.status, reply.headers.get("Location")) == (302, "/page")
    assert [path for _method, path, _headers, _content in received] == ["/moved"]


def test_an_answer_made_by_hand_has_no_content_and_no_headers():
    reply = Reply("https://arxiv.org/abs/2606.01234", 404)
    assert (reply.body, reply.headers.get("Location")) == (b"", None)


class KeptOpen(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    peers: list[int]
    closing: bool

    def do_GET(self):
        self.peers.append(self.client_address[1])
        self.send_response(200)
        self.send_header("Content-Length", "4")
        self.end_headers()
        self.wfile.write(b"page")
        self.close_connection = self.closing

    def log_message(self, format, *args):  # noqa: A002, ARG002
        return


def kept_open(closing):
    handler = type("Handler", (KeptOpen,), {"peers": [], "closing": closing})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    return server, handler.peers


@pytest.mark.parametrize("closing", [False, True])
def test_requests_in_a_row_share_one_connection_and_one_the_server_closed_quietly_is_replaced(closing):
    server, peers = kept_open(closing)
    connections = Connections()
    address = f"http://127.0.0.1:{server.server_port}"
    try:
        replies = [connections.get(f"{address}/html/{number}", WAIT) for number in range(3)]
    finally:
        server.shutdown()
        server.server_close()
    assert [reply.body for reply in replies] == [b"page"] * 3
    assert len(peers) == 3
    assert len(set(peers)) == (3 if closing else 1)


class Proxy(BaseHTTPRequestHandler):
    seen: list[tuple[str, str, str | None]]

    def do_GET(self):
        self.seen.append((self.command, self.path, self.headers.get("Proxy-Authorization")))
        self.send_response(200)
        self.send_header("Content-Length", "4")
        self.end_headers()
        self.wfile.write(b"page")

    def do_CONNECT(self):
        self.seen.append((self.command, self.path, self.headers.get("Proxy-Authorization")))
        self.send_response(403)
        self.end_headers()

    def log_message(self, format, *args):  # noqa: A002, ARG002
        return


PROXY_VARIABLES = ("http_proxy", "https_proxy", "no_proxy", "all_proxy", "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY")


@pytest.fixture
def proxy(monkeypatch):
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    handler = type("Handler", (Proxy,), {"seen": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
    yield server.server_port, handler.seen, monkeypatch
    server.shutdown()
    server.server_close()


def by_urllib(url):
    try:
        with urllib.request.build_opener().open(url, timeout=10) as response:
            return response.read()
    except OSError as error:
        return error


def test_a_plain_request_goes_through_the_proxy_of_the_environment_as_urllib_sends_it(proxy):
    port, seen, monkeypatch = proxy
    monkeypatch.setenv("http_proxy", f"http://reader:p%40ss@127.0.0.1:{port}")
    url = "http://papers.invalid/html/2606.06038?from=axv"
    assert by_urllib(url) == b"page"
    assert get(url).body == b"page"
    assert seen[0][:2] == ("GET", url)
    assert seen[1] == seen[0]
    assert seen[0][2] == "Basic " + base64.b64encode(b"reader:p@ss").decode()


def test_a_secure_request_is_tunneled_through_the_proxy_of_the_environment_as_urllib_asks_for_it(proxy):
    port, seen, monkeypatch = proxy
    monkeypatch.setenv("HTTPS_PROXY", f"reader:secret@127.0.0.1:{port}")
    url = "https://papers.invalid/pdf/2606.02755"
    assert isinstance(by_urllib(url), OSError)
    with pytest.raises(WebError, match=rf"^papers\.invalid could not be reached through the proxy 127\.0\.0\.1:{port}: Tunnel connection failed: 403"):
        get(url)
    assert seen == [("CONNECT", "papers.invalid:443", "Basic " + base64.b64encode(b"reader:secret").decode())] * 2


def test_a_proxy_that_cannot_be_reached_is_named_in_the_error_without_its_credentials(proxy):
    _port, _seen, monkeypatch = proxy
    closed = socket.socket()
    closed.bind(("127.0.0.1", 0))
    port = closed.getsockname()[1]
    closed.close()
    monkeypatch.setenv("https_proxy", f"http://reader:secret@127.0.0.1:{port}")
    with pytest.raises(WebError, match=rf"^export\.arxiv\.org could not be reached through the proxy 127\.0\.0\.1:{port}: \[Errno \d+\] Connection refused$"):
        get("https://export.arxiv.org/html/2606.06038")


def test_a_host_named_in_no_proxy_is_reached_directly(proxy, storage):
    _port, seen, monkeypatch = proxy
    address, received = storage
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "localhost,127.0.0.1")
    assert by_urllib(f"{address}/page") == b"the page"
    assert get(f"{address}/page").body == b"the page"
    assert ([path for _method, path, _headers, _content in received], seen) == (["/page", "/page"], [])


OAI_FIXTURES = Path(__file__).parent.parent / "fixtures" / "oai"
FIRST_BYTE_TIMEOUT = (OAI_FIXTURES / "first-byte-timeout.headers").read_bytes() + (OAI_FIXTURES / "first-byte-timeout.html").read_bytes()
PATIENCE = 0.5


def answering(behave):
    server = socket.create_server(("127.0.0.1", 0))

    def serve():
        with server, server.accept()[0] as connection, suppress(BrokenPipeError):
            connection.recv(65536)
            behave(connection)

    threading.Thread(target=serve, daemon=True).start()
    return f"http://127.0.0.1:{server.getsockname()[1]}/oai?verb=ListRecords"


def timed(url):
    started = time.monotonic()
    with pytest.raises(WebError) as raised:
        content_of(Connections().get(url, PATIENCE))
    return str(raised.value), time.monotonic() - started


def test_the_answer_a_cache_in_front_of_arxiv_gives_up_with_is_reported_with_its_reason_and_retry_after():
    url = answering(lambda connection: (time.sleep(0.2), connection.sendall(FIRST_BYTE_TIMEOUT)))
    message, _took = timed(url)
    assert re.fullmatch(
        r"127\.0\.0\.1 answered 503 first byte timeout after 0\.[2-4] seconds, with Retry-After: 0; nothing more is requested in this run", message
    )


def test_a_server_that_never_answers_is_given_up_on_when_the_time_for_a_request_is_over():
    message, took = timed(answering(lambda _connection: time.sleep(3)))
    assert message == "127.0.0.1 sent no answer in the 0.5 seconds after being asked; a request may take at most 0.5 seconds"
    assert took < 1


def test_an_answer_that_keeps_trickling_in_is_given_up_on_when_the_time_for_a_request_is_over():
    def trickle(connection):
        connection.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 40\r\n\r\n")
        for _ in range(40):
            time.sleep(0.1)
            connection.sendall(b"x")

    message, took = timed(answering(trickle))
    assert re.fullmatch(r"127\.0\.0\.1 had not finished answering 0\.5 seconds after being asked; a request may take at most 0\.5 seconds", message)
    assert took < 1
