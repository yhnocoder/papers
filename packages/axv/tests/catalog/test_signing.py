from datetime import UTC, datetime

from axv.catalog.signing import Credentials, Message, signed

PUBLISHED_EXAMPLE = Credentials("AKIAIOSFODNN7EXAMPLE", "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY", "us-east-1")
MOMENT = datetime(2013, 5, 24, tzinfo=UTC)
SCOPE = "AKIAIOSFODNN7EXAMPLE/20130524/us-east-1/s3/aws4_request"


def test_signs_a_request_without_content_as_the_published_example_does():
    headers = signed(Message("GET", "https://examplebucket.s3.amazonaws.com/test.txt", {"Range": "bytes=0-9"}, b""), PUBLISHED_EXAMPLE, MOMENT)
    signature = "f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41"
    assert headers["authorization"] == f"AWS4-HMAC-SHA256 Credential={SCOPE},SignedHeaders=host;range;x-amz-content-sha256;x-amz-date,Signature={signature}"
    assert headers["x-amz-content-sha256"] == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    assert (headers["x-amz-date"], headers["host"], headers["range"]) == ("20130524T000000Z", "examplebucket.s3.amazonaws.com", "bytes=0-9")


def test_signs_a_request_with_content_as_the_published_example_does():
    sent = {"Date": "Fri, 24 May 2013 00:00:00 GMT", "x-amz-storage-class": "REDUCED_REDUNDANCY"}
    headers = signed(Message("PUT", "https://examplebucket.s3.amazonaws.com/test%24file.text", sent, b"Welcome to Amazon S3."), PUBLISHED_EXAMPLE, MOMENT)
    signature = "98ad721746da40c64f1a55b78f14c238d841ea1380cd77a1b5971af0ece108bd"
    names = "date;host;x-amz-content-sha256;x-amz-date;x-amz-storage-class"
    assert headers["authorization"] == f"AWS4-HMAC-SHA256 Credential={SCOPE},SignedHeaders={names},Signature={signature}"


def test_signs_a_request_with_a_query_as_the_published_example_does():
    headers = signed(Message("GET", "https://examplebucket.s3.amazonaws.com/?max-keys=2&prefix=J", {}, b""), PUBLISHED_EXAMPLE, MOMENT)
    assert headers["authorization"].endswith("Signature=34b48302e7b5fa45bde8084f4b7868a86f0a534bc59db6670ed5711ef69dc6f7")
