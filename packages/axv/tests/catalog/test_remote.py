import re
from datetime import UTC, date, datetime

import pyarrow.parquet as pq
import pytest

from axv.catalog.record import Record
from axv.catalog.remote import AlreadyThereError, RemoteError, RemoteStore, open_remote

NOW = datetime(2026, 12, 15, 6, 0, 7, tzinfo=UTC)
SUBMITTED = datetime(2026, 12, 14, 17, 30, tzinfo=UTC)
ROW = Record("2612.20001", 1, SUBMITTED, SUBMITTED, date(2026, 12, 15), "A Title", "Ada Lovelace", "An abstract.", ("cs.LG",), None, None, None, None, "oai")
DAILY = "data/daily/2026-12-15-1.parquet"
KEYS = {
    "AXV_CATALOG_S3_ENDPOINT": "https://account.example.invalid",
    "AXV_CATALOG_S3_ACCESS_KEY_ID": "key-id",
    "AXV_CATALOG_S3_SECRET_ACCESS_KEY": "not-a-real-secret",
}


def folder_remote(tmp_path):
    return open_remote("bucket", {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}, lambda: NOW)


class Storage:
    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def __call__(self, method, url, headers, content, report):
        report(len(content))
        self.asked.append((method, url, dict(headers), content))
        return self.answers.pop(0)


def kept(tmp_path, files):
    for name, content in files.items():
        path = tmp_path / "remote" / "bucket" / "v2026-12-14" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    return folder_remote(tmp_path)


def test_lists_every_file_below_the_version_of_the_catalog_with_its_size(tmp_path):
    remote = kept(tmp_path, {"state.json": b"{}", "data/base-2026-12-11.parquet": b"12345", "data/daily/2026-12-14-1.parquet": b"123"})
    (tmp_path / "remote" / "bucket" / "catalog").mkdir()
    (tmp_path / "remote" / "bucket" / "catalog" / "state.json").write_bytes(b"older")
    assert remote.name == "bucket/v2026-12-14"
    assert remote.files() == {"state.json": 2, "data/base-2026-12-11.parquet": 5, "data/daily/2026-12-14-1.parquet": 3}


def test_a_version_nothing_was_written_under_lists_as_empty(tmp_path):
    assert folder_remote(tmp_path).files() == {}


def test_reads_and_downloads_a_file(tmp_path):
    remote = kept(tmp_path, {"state.json": b"{}", "data/base-2026-12-11.parquet": b"12345"})
    received = []
    remote.download("data/base-2026-12-11.parquet", tmp_path / "copy", received.append)
    assert (remote.read("state.json"), (tmp_path / "copy").read_bytes(), sum(received)) == (b"{}", b"12345", 5)


def test_a_file_that_is_not_there_is_an_error_that_names_it(tmp_path):
    remote = kept(tmp_path, {"state.json": b"{}"})
    with pytest.raises(RemoteError, match=re.escape("bucket/v2026-12-14/data/base-2026-12-11.parquet cannot be downloaded")):
        remote.download("data/base-2026-12-11.parquet", tmp_path / "copy", lambda _amount: None)
    with pytest.raises(RemoteError, match=re.escape("bucket/v2026-12-14/other.json cannot be read")):
        remote.read("other.json")


@pytest.mark.parametrize(
    ("variables", "missing"),
    [
        ({}, "AXV_CATALOG_S3_ENDPOINT, AXV_CATALOG_S3_ACCESS_KEY_ID, AXV_CATALOG_S3_SECRET_ACCESS_KEY"),
        (
            {"AXV_CATALOG_S3_ENDPOINT": "https://example.invalid", "AXV_CATALOG_S3_ACCESS_KEY_ID": ""},
            "AXV_CATALOG_S3_ACCESS_KEY_ID, AXV_CATALOG_S3_SECRET_ACCESS_KEY",
        ),
        ({"AXV_CATALOG_S3_ENDPOINT": "https://example.invalid", "AXV_CATALOG_S3_ACCESS_KEY_ID": "id"}, "AXV_CATALOG_S3_SECRET_ACCESS_KEY"),
    ],
)
def test_names_the_environment_variables_that_are_missing(variables, missing):
    with pytest.raises(RemoteError, match=f"needs the environment variables {missing}$"):
        open_remote("bucket", variables, lambda: NOW)


def test_a_folder_takes_a_new_file_once_and_keeps_the_first(tmp_path):
    remote = folder_remote(tmp_path)
    remote.create(DAILY, b"first")
    with pytest.raises(AlreadyThereError, match=re.escape(f"bucket/v2026-12-14/{DAILY} already exists, so another run wrote it first")):
        remote.create(DAILY, b"second")
    remote.replace("state.json", b"{}")
    remote.replace("state.json", b'{"later": 1}')
    assert remote.files() == {DAILY: 5, "state.json": 12}
    assert (remote.read(DAILY), remote.read("state.json")) == (b"first", b'{"later": 1}')


def test_the_storage_is_asked_to_take_a_new_file_only_if_it_holds_none_of_that_name():
    storage = Storage((200, b""))
    open_remote("bucket", KEYS, lambda: NOW, storage).create(DAILY, b"content")
    [(method, url, headers, content)] = storage.asked
    assert (method, url, content) == ("PUT", f"https://account.example.invalid/bucket/v2026-12-14/{DAILY}", b"content")
    assert (headers["if-none-match"], headers["x-amz-date"], headers["host"]) == ("*", "20261215T060007Z", "account.example.invalid")
    assert headers["authorization"].startswith(
        "AWS4-HMAC-SHA256 Credential=key-id/20261215/auto/s3/aws4_request,SignedHeaders=content-type;host;if-none-match;x-amz-content-sha256;x-amz-date,"
    )
    assert "not-a-real-secret" not in str(storage.asked)


@pytest.mark.parametrize(
    "answer",
    [
        (412, b"<Error><Code>PreconditionFailed</Code></Error>"),
        (409, b"<Error><Code>ObjectLockedByBucketPolicy</Code></Error>"),
    ],
)
def test_a_file_the_storage_already_holds_or_has_locked_counts_as_written_by_another_run(answer):
    with pytest.raises(AlreadyThereError, match="another run wrote it first; nothing of this run is kept"):
        open_remote("bucket", KEYS, lambda: NOW, Storage(answer)).create(DAILY, b"content")


def test_any_other_refusal_of_the_storage_is_reported_with_its_code():
    remote = open_remote("bucket", KEYS, lambda: NOW, Storage((403, b"<Error><Code>AccessDenied</Code><Message>no</Message></Error>"), (500, b"")))
    with pytest.raises(RemoteError, match=re.escape(f"{DAILY} was not written: the storage answered 403 AccessDenied")) as raised:
        remote.create(DAILY, b"content")
    assert not isinstance(raised.value, AlreadyThereError)
    with pytest.raises(RemoteError, match=r"state\.json was not written: the storage answered 500$"):
        remote.replace("state.json", b"{}")


def test_the_state_is_written_over_whatever_is_there():
    storage = Storage((200, b""))
    open_remote("bucket", KEYS, lambda: NOW, storage).replace("state.json", b"{}")
    [(method, url, headers, content)] = storage.asked
    assert (method, url, content) == ("PUT", "https://account.example.invalid/bucket/v2026-12-14/state.json", b"{}")
    assert "if-none-match" not in headers


def test_a_remote_catalog_tells_what_it_holds_and_names_the_next_file_of_a_day(tmp_path):
    store = RemoteStore(folder_remote(tmp_path))
    store.add("data/base-2026-12-11.parquet", [ROW, Record(**{**{name: getattr(ROW, name) for name in ROW.__slots__}, "version": 2})])
    store.add(DAILY, [Record(**{**{name: getattr(ROW, name) for name in ROW.__slots__}, "id": "2612.20002", "oai_datestamp": date(2026, 12, 16)})])
    store.write_state({"last_run": {}})
    fresh = RemoteStore(folder_remote(tmp_path))
    held = fresh.held()
    assert (held.versions, held.latest_datestamp) == ({"2612.20001": {1, 2}, "2612.20002": {1}}, date(2026, 12, 16))
    assert (fresh.daily_name(date(2026, 12, 15)), fresh.daily_name(date(2026, 12, 16))) == (
        "data/daily/2026-12-15-2.parquet",
        "data/daily/2026-12-16-1.parquet",
    )
    assert (fresh.shown(), fresh.shown("state.json")) == ("bucket/v2026-12-14", "bucket/v2026-12-14/state.json")
    assert pq.read_table(tmp_path / "remote" / "bucket" / "v2026-12-14" / DAILY).num_rows == 1


def test_a_run_that_another_run_overtook_fails_and_leaves_the_other_file_alone(tmp_path):
    slow, fast = RemoteStore(folder_remote(tmp_path)), RemoteStore(folder_remote(tmp_path))
    assert slow.daily_name(date(2026, 12, 15)) == fast.daily_name(date(2026, 12, 15)) == DAILY
    fast.add(DAILY, [ROW])
    written = (tmp_path / "remote" / "bucket" / "v2026-12-14" / DAILY).read_bytes()
    with pytest.raises(AlreadyThereError):
        slow.add(DAILY, [ROW, ROW])
    assert (tmp_path / "remote" / "bucket" / "v2026-12-14" / DAILY).read_bytes() == written


def test_a_remote_catalog_with_a_file_of_another_name_is_not_read(tmp_path):
    kept(tmp_path, {"data/base.parquet": b"", "state.json": b"{}"})
    with pytest.raises(RemoteError, match=re.escape("bucket/v2026-12-14 holds files that do not belong to a catalog: data/base.parquet")):
        RemoteStore(folder_remote(tmp_path)).held()
    with pytest.raises(RemoteError, match="is not a name the catalog gives a data file"):
        RemoteStore(folder_remote(tmp_path)).add("data/base.parquet", [ROW])


def test_a_new_file_reports_how_much_of_it_went_out(tmp_path):
    sent = []
    open_remote("bucket", KEYS, lambda: NOW, Storage((200, b""))).create(DAILY, b"content", sent.append)
    folder_remote(tmp_path).create(DAILY, b"content", sent.append)
    assert sent == [7, 7]


def test_the_kind_of_content_is_sent_along_and_signed():
    storage = Storage((200, b""), (200, b""))
    remote = open_remote("bucket", KEYS, lambda: NOW, storage)
    remote.create(DAILY, b"content")
    remote.replace("state.json", b"{}")
    assert [asked[2]["content-type"] for asked in storage.asked] == ["application/octet-stream", "application/json"]
    assert "SignedHeaders=content-type;host;x-amz-content-sha256;x-amz-date," in storage.asked[1][2]["authorization"]
