import re
from datetime import UTC, date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest
from support.oai_pages import FIRST, SECOND, page, record

from axv.catalog.config import Scope
from axv.catalog.oai import ENDPOINT, OaiError, pages, read_page, requested_set
from axv.catalog.record import Record

SCOPE = Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))


def test_a_record_becomes_the_row_of_its_highest_version():
    read = read_page(page(record(more="<comments>12 pages,\n  3 figures</comments><doi>10.1000/x</doi>")), SCOPE)
    assert read.records == [
        Record(
            id="2606.01234",
            version=2,
            submitted=datetime(2026, 12, 14, 9, 0, tzinfo=UTC),
            first_submitted=datetime(2026, 6, 2, 17, 30, tzinfo=UTC),
            oai_datestamp=date(2026, 12, 15),
            title="A Title",
            authors="Ada Lovelace, Alan Turing",
            abstract="We don't assume x < y.\nSecond paragraph continues here.",
            cats=("math.OC", "cs.LG"),
            comments="12 pages, 3 figures",
            license="http://creativecommons.org/licenses/by/4.0/",
            journal_ref=None,
            doi="10.1000/x",
            source="oai",
        ),
    ]
    assert (read.seen, read.deleted, read.invalid, read.token) == (1, 0, {}, None)


def test_versions_are_ordered_by_number_whatever_order_they_come_in():
    tenth = SECOND.replace("v2", "v10").replace("14 Dec", "15 Dec").replace("Mon", "Tue")
    (kept,) = read_page(page(record(versions=tenth + SECOND + FIRST)), SCOPE).records
    assert (kept.version, kept.submitted, kept.first_submitted) == (10, datetime(2026, 12, 15, 9, 0, tzinfo=UTC), datetime(2026, 6, 2, 17, 30, tzinfo=UTC))


def test_records_out_of_scope_are_counted_but_not_kept():
    early = FIRST.replace("02 Jun 2026", "30 Dec 2025").replace("Tue", "Tue")
    read = read_page(page(record(), record("2606.01235", categories="math.OC"), record("2512.00001", versions=early), record("2606.01236", versions="")), SCOPE)
    assert (read.seen, [kept.id for kept in read.records], read.invalid) == (4, ["2606.01234"], {})


def test_deleted_records_are_counted_and_skipped():
    gone = '<record><header status="deleted"><identifier>oai:arXiv.org:2606.09999</identifier><datestamp>2026-12-15</datestamp></header></record>'
    read = read_page(page(gone, record()), SCOPE)
    assert (read.seen, read.deleted, [kept.id for kept in read.records]) == (2, 1, ["2606.01234"])


def test_a_record_that_breaks_the_rules_of_a_row_is_reported_and_left_out():
    read = read_page(page(record(title="  "), record("2606.01235")), SCOPE)
    assert read.invalid == {"2606.01234v2": ["title is empty"]}
    assert [kept.id for kept in read.records] == ["2606.01235"]


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        ("<resumptionToken/>", None),
        ("", None),
        ('<resumptionToken expirationDate="2026-12-16T00:00:00Z">verb%3DListRecords%26skip%3D1300</resumptionToken>', "verb%3DListRecords%26skip%3D1300"),
    ],
)
def test_the_token_says_whether_there_is_another_page(token, expected):
    assert read_page(page(record(), following=token), SCOPE).token == expected


def test_a_request_that_matches_nothing_is_an_empty_page():
    read = read_page(page(following="", error='<error code="noRecordsMatch">No records match</error>'), SCOPE)
    assert (read.seen, read.deleted, read.records, read.invalid, read.token) == (0, 0, [], {}, None)


def test_a_refusal_by_the_server_is_an_error_with_its_reason():
    with pytest.raises(OaiError, match=re.escape("the server refused the request; badResumptionToken: The token has expired")):
        read_page(page(following="", error='<error code="badResumptionToken">The token\n has expired</error>'), SCOPE)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        (b"<html><body>Rate exceeded", "the response is not XML"),
        (b"<html><body>Rate exceeded</body></html>", "the response is not an OAI-PMH document"),
        (page(following=""), "the response holds neither records nor an error"),
    ],
)
def test_a_response_that_is_not_a_page_is_an_error(content, complaint):
    with pytest.raises(OaiError, match=re.escape(complaint)):
        read_page(content, SCOPE)


@pytest.mark.parametrize(
    "broken",
    [
        record(datestamp="yesterday"),
        record(versions=FIRST.replace("Tue, 02 Jun 2026 17:30:00 GMT", "soon")),
        record(versions=FIRST.replace("v1", "first")),
        record().replace("<id>2606.01234</id>", ""),
        record().replace("<id>2606.01234</id>", "<id> </id>"),
        "<record><header><identifier>oai:arXiv.org:2606.01234</identifier><datestamp>2026-12-15</datestamp></header></record>",
    ],
)
def test_a_record_that_cannot_be_read_is_reported_and_the_rest_of_the_page_is_kept(broken):
    read = read_page(page(record("2606.01230"), broken, record("2606.01239")), SCOPE)
    assert read.invalid == {"2606.01234": ["cannot be read as a record in the arXivRaw format"]}
    assert (read.seen, [kept.id for kept in read.records]) == (3, ["2606.01230", "2606.01239"])


def test_a_record_outside_the_categories_is_skipped_before_anything_else_of_it_is_read():
    broken = record(categories="math.OC", versions=FIRST.replace("Tue, 02 Jun 2026 17:30:00 GMT", "soon"))
    read = read_page(page(broken, record("2606.01239")), SCOPE)
    assert (read.seen, read.invalid, [kept.id for kept in read.records]) == (2, {}, ["2606.01239"])


class Server:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []
        self.pauses = []

    def fetch(self, url):
        split = urlsplit(url)
        assert f"{split.scheme}://{split.netloc}{split.path}" == ENDPOINT
        self.requests.append({name: values[0] for name, values in parse_qs(split.query, strict_parsing=True).items()})
        return self.responses.pop(0)

    def pause(self, seconds):
        self.pauses.append((len(self.requests), seconds))


LATER = '<resumptionToken expirationDate="2026-12-16T00:00:00Z">verb%3DListRecords%26from%3D2026-12-14%26skip%3D1300</resumptionToken>'


def test_pages_are_requested_from_a_day_onwards_until_no_token_is_left():
    server = Server(page(record("2606.01230"), following=LATER), page(record("2606.01231"), following=LATER), page(record("2606.01232")))
    read = list(pages(date(2026, 12, 14), SCOPE, server.fetch, server.pause))
    assert [[kept.id for kept in each.records] for each in read] == [["2606.01230"], ["2606.01231"], ["2606.01232"]]
    resumed = {"verb": "ListRecords", "resumptionToken": "verb%3DListRecords%26from%3D2026-12-14%26skip%3D1300"}
    assert server.requests == [{"verb": "ListRecords", "metadataPrefix": "arXivRaw", "from": "2026-12-14", "set": "cs"}, resumed, resumed]
    assert server.pauses == [(1, 3.0), (2, 3.0)]


def test_a_single_page_is_one_request_without_a_pause():
    server = Server(page(following="", error='<error code="noRecordsMatch">No records match</error>'))
    assert [each.seen for each in pages(date(2026, 12, 14), SCOPE, server.fetch, server.pause)] == [0]
    assert (len(server.requests), server.pauses) == (1, [])


def test_nothing_more_is_requested_after_a_page_that_cannot_be_read():
    server = Server(page(record(), following=LATER), b"<html>Rate exceeded</html>", page(record()))
    with pytest.raises(OaiError):
        list(pages(date(2026, 12, 14), SCOPE, server.fetch, server.pause))
    assert len(server.requests) == 2


def test_only_computer_science_is_requested_while_every_category_belongs_to_it():
    assert requested_set(Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))) == "cs"
    assert requested_set(Scope(frozenset({"cs.LG", "stat.ML"}), date(2026, 1, 1))) is None
    server = Server(page(record()))
    list(pages(date(2026, 12, 14), Scope(frozenset({"cs.LG", "stat.ML"}), date(2026, 1, 1)), server.fetch, server.pause))
    assert server.requests == [{"verb": "ListRecords", "metadataPrefix": "arXivRaw", "from": "2026-12-14"}]
