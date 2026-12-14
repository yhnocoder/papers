import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from axv.web import Reply, WebError, content_of, get, send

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


def test_get_returns_a_refusal_as_an_answer_without_its_content(storage):
    address, _received = storage
    reply = get(f"{address}/absent")
    assert (reply.status, reply.body) == (404, b"")
    with pytest.raises(WebError, match=r"^127\.0\.0\.1 answered 404; nothing more is requested in this run$"):
        content_of(reply)


def test_get_does_not_follow_to_another_address(storage):
    address, received = storage
    reply = get(f"{address}/moved")
    assert (reply.status, reply.headers.get("Location")) == (302, "/page")
    assert [path for _method, path, _headers, _content in received] == ["/moved"]


def test_an_answer_made_by_hand_has_no_content_and_no_headers():
    reply = Reply("https://arxiv.org/abs/2606.01234", 404)
    assert (reply.body, reply.headers.get("Location")) == (b"", None)
