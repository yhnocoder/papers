import re
from datetime import UTC, datetime

import pytest
from support.s3 import FakeS3, etag

from axv.common.buckets import POOL_KEYS
from axv.common.storage import ONLY_IF_ABSENT, Bucket, ConflictError, StorageError, only_if, storage_of

NOW = datetime(2026, 12, 19, 8, 0, 5, tzinfo=UTC)


def bucket_on(fake, name="pool"):
    return Bucket(storage_of(POOL_KEYS, fake.variables(), lambda: NOW), name)


def test_lists_every_key_under_a_prefix_across_pages_with_the_md5_the_storage_gives_as_its_etag():
    with FakeS3(page_size=2) as fake:
        for key in ("runs/a/1", "runs/a/2", "runs/b/3", "runs/b/4 with space", "glossary.json"):
            fake.put("pool", key, key.encode())
        listed = bucket_on(fake).keys("runs/")
        pages = [request["query"] for request in fake.requests]
    assert listed == {key: etag(key.encode()) for key in ("runs/a/1", "runs/a/2", "runs/b/3", "runs/b/4 with space")}
    assert [page.get("continuation-token") for page in pages] == [None, ["2"]]
    assert all(page["prefix"] == ["runs/"] and page["list-type"] == ["2"] for page in pages)


def test_every_request_is_signed_with_the_keys_of_its_bucket_and_says_what_it_carries():
    with FakeS3() as fake:
        bucket_on(fake).put("editions/2026-12-10/edition.json", b"{}", ONLY_IF_ABSENT)
        bucket_on(fake).put("editions/2026-12-10/a.png", b"png", {})
        [first, second] = fake.requests
    assert (first["method"], first["path"], first["headers"]["if-none-match"]) == ("PUT", "/pool/editions/2026-12-10/edition.json", "*")
    assert (first["headers"]["content-type"], second["headers"]["content-type"]) == ("application/json", "image/png")
    assert first["headers"]["authorization"].startswith("AWS4-HMAC-SHA256 Credential=pool-key/20261219/auto/s3/aws4_request,SignedHeaders=")
    assert "pool-secret" not in str(fake.requests)


def test_a_write_whose_condition_fails_is_a_conflict_and_leaves_the_object_as_it_was():
    with FakeS3() as fake:
        fake.put("pool", "glossary.json", b"theirs")
        bucket = bucket_on(fake)
        with pytest.raises(ConflictError, match=re.escape("pool/glossary.json changed in the bucket")):
            bucket.put("glossary.json", b"mine", ONLY_IF_ABSENT)
        with pytest.raises(ConflictError):
            bucket.put("glossary.json", b"mine", only_if(etag(b"what I read")))
        bucket.put("glossary.json", b"mine", only_if(etag(b"theirs")))
        assert fake.objects["pool", "glossary.json"] == b"mine"


def test_a_missing_key_reads_as_nothing_and_looks_up_as_absent():
    with FakeS3() as fake:
        fake.put("zh", "papers/2612.16829v1/2612.16829v1.zh.pdf", b"%PDF")
        bucket = bucket_on(fake, "zh")
        assert (bucket.get("papers/x"), bucket.has("papers/x")) == (None, False)
        assert (bucket.get("papers/2612.16829v1/2612.16829v1.zh.pdf"), bucket.has("papers/2612.16829v1/2612.16829v1.zh.pdf")) == (b"%PDF", True)
        assert [request["method"] for request in fake.requests] == ["GET", "HEAD", "GET", "HEAD"]


def test_names_the_environment_variables_that_are_missing():
    with pytest.raises(StorageError, match=re.escape("need the environment variables AXV_POOL_S3_ACCESS_KEY_ID, AXV_POOL_S3_SECRET_ACCESS_KEY")):
        storage_of(POOL_KEYS, {"AXV_S3_ENDPOINT": "https://example.invalid"}, lambda: NOW)
