import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit
from xml.sax.saxutils import escape

ENDPOINT_VARIABLE = "AXV_S3_ENDPOINT"
KEYS = {
    "AXV_POOL_S3_ACCESS_KEY_ID": "pool-key",
    "AXV_POOL_S3_SECRET_ACCESS_KEY": "pool-secret",
    "AXV_ZH_S3_ACCESS_KEY_ID": "zh-key",
    "AXV_ZH_S3_SECRET_ACCESS_KEY": "zh-secret",
}
NAMESPACE = "http://s3.amazonaws.com/doc/2006-03-01/"
ERROR = '<?xml version="1.0" encoding="UTF-8"?><Error><Code>{code}</Code><Message>{message}</Message></Error>'
PRECONDITION_FAILED = ERROR.format(code="PreconditionFailed", message="At least one of the pre-conditions you specified did not hold").encode()
NO_SUCH_KEY = ERROR.format(code="NoSuchKey", message="The specified key does not exist.").encode()
NOT_ASKED_FOR = ERROR.format(code="NotImplemented", message="this fake storage was not told how to answer").encode()


def etag(content):
    return hashlib.md5(content, usedforsecurity=False).hexdigest()


class FakeS3:
    def __init__(self, page_size=1000):
        self.objects: dict[tuple[str, str], bytes] = {}
        self.requests = []
        self.page_size = page_size
        self.lock = threading.Lock()
        handler = type("Handler", (Handler,), {"storage": self})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def variables(self):
        return {ENDPOINT_VARIABLE: self.endpoint, **KEYS}

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_exc):
        self.server.shutdown()
        self.server.server_close()

    def keys(self, bucket):
        return sorted(key for held, key in self.objects if held == bucket)

    def put(self, bucket, key, content):
        self.objects[bucket, key] = content

    def listing(self, bucket, query):
        prefix = query.get("prefix", [""])[0]
        keys = [key for key in self.keys(bucket) if key.startswith(prefix)]
        start = int(query.get("continuation-token", ["0"])[0])
        page = keys[start : start + self.page_size]
        truncated = start + self.page_size < len(keys)
        contents = "".join(
            f"<Contents><Key>{escape(key)}</Key><ETag>&quot;{etag(self.objects[bucket, key])}&quot;</ETag>"
            f"<Size>{len(self.objects[bucket, key])}</Size><StorageClass>STANDARD</StorageClass></Contents>"
            for key in page
        )
        token = f"<NextContinuationToken>{start + self.page_size}</NextContinuationToken>" if truncated else ""
        body = (
            f'<?xml version="1.0" encoding="UTF-8"?><ListBucketResult xmlns="{NAMESPACE}"><Name>{bucket}</Name><Prefix>{escape(prefix)}</Prefix>'
            f"<KeyCount>{len(page)}</KeyCount><MaxKeys>{self.page_size}</MaxKeys><IsTruncated>{'true' if truncated else 'false'}</IsTruncated>"
            f"{contents}{token}</ListBucketResult>"
        )
        return 200, body.encode()

    def answer(self, method, path, query, headers, content):  # noqa: PLR0911
        bucket, _, key = unquote(path).lstrip("/").partition("/")
        held = self.objects.get((bucket, key))
        if method == "GET" and not key and query.get("list-type") == ["2"]:
            return self.listing(bucket, query)
        if method in ("GET", "HEAD") and key:
            return (200, held) if held is not None else (404, NO_SUCH_KEY)
        if method == "DELETE" and key:
            self.objects.pop((bucket, key), None)
            return 204, b""
        if method == "PUT" and key:
            if headers.get("if-none-match") == "*" and held is not None:
                return 412, PRECONDITION_FAILED
            if "if-match" in headers and (held is None or headers["if-match"].strip('"') != etag(held)):
                return 412, PRECONDITION_FAILED
            self.objects[bucket, key] = content
            return 200, b""
        return 501, NOT_ASKED_FOR


class Handler(BaseHTTPRequestHandler):
    storage: FakeS3

    def log_message(self, format, *args):  # noqa: A002
        pass

    def handle_one(self, method):
        split = urlsplit(self.path)
        length = int(self.headers.get("content-length") or 0)
        content = self.rfile.read(length) if length else b""
        headers = {name.lower(): value for name, value in self.headers.items()}
        query = parse_qs(split.query, keep_blank_values=True)
        with self.storage.lock:
            self.storage.requests.append({"method": method, "path": unquote(split.path), "query": query, "headers": headers})
            status, body = self.storage.answer(method, split.path, query, headers, content)
        self.send_response(status)
        if status == 200 and method in ("GET", "HEAD") and "list-type" not in query:
            self.send_header("ETag", f'"{etag(body)}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        self.handle_one("GET")

    def do_HEAD(self):
        self.handle_one("HEAD")

    def do_PUT(self):
        self.handle_one("PUT")

    def do_DELETE(self):
        self.handle_one("DELETE")
