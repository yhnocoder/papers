import re
from datetime import UTC, date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
from support.oai_pages import FIRST, SECOND, page, record

from axv.catalog.config import Scope
from axv.catalog.oai import ENDPOINT, OaiError, pages, read_page, requested_set
from axv.catalog.record import Record
from axv.common.web import Reply, WebError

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

    def get(self, url):
        split = urlsplit(url)
        assert f"{split.scheme}://{split.netloc}{split.path}" == ENDPOINT
        self.requests.append({name: values[0] for name, values in parse_qs(split.query, strict_parsing=True).items()})
        answer = self.responses.pop(0)
        return answer if isinstance(answer, Reply) else Reply(url, 200, answer)


LATER = '<resumptionToken expirationDate="2026-12-16T00:00:00Z">verb%3DListRecords%26from%3D2026-12-14%26skip%3D1300</resumptionToken>'


def test_pages_are_requested_from_a_day_onwards_until_no_token_is_left():
    server = Server(page(record("2606.01230"), following=LATER), page(record("2606.01231"), following=LATER), page(record("2606.01232")))
    read = list(pages(date(2026, 12, 14), SCOPE, server.get))
    assert [[kept.id for kept in each.records] for each in read] == [["2606.01230"], ["2606.01231"], ["2606.01232"]]
    resumed = {"verb": "ListRecords", "resumptionToken": "verb%3DListRecords%26from%3D2026-12-14%26skip%3D1300"}
    assert server.requests == [{"verb": "ListRecords", "metadataPrefix": "arXivRaw", "from": "2026-12-14", "set": "cs"}, resumed, resumed]


def test_a_single_page_is_one_request():
    server = Server(page(following="", error='<error code="noRecordsMatch">No records match</error>'))
    assert [each.seen for each in pages(date(2026, 12, 14), SCOPE, server.get)] == [0]
    assert len(server.requests) == 1


def test_nothing_more_is_requested_after_a_page_that_cannot_be_read():
    server = Server(page(record(), following=LATER), b"<html>Rate exceeded</html>", page(record()))
    with pytest.raises(OaiError):
        list(pages(date(2026, 12, 14), SCOPE, server.get))
    assert len(server.requests) == 2


@pytest.mark.parametrize("status", [301, 403, 429, 503])
def test_nothing_more_is_requested_after_an_answer_that_is_not_the_page(status):
    server = Server(page(record(), following=LATER), Reply(ENDPOINT, status), page(record()))
    with pytest.raises(WebError, match=rf"^oaipmh\.arxiv\.org answered {status}; nothing more is requested in this run$"):
        list(pages(date(2026, 12, 14), SCOPE, server.get))
    assert len(server.requests) == 2


def test_only_computer_science_is_requested_while_every_category_belongs_to_it():
    assert requested_set(Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))) == "cs"
    assert requested_set(Scope(frozenset({"cs.LG", "stat.ML"}), date(2026, 1, 1))) is None
    server = Server(page(record()))
    list(pages(date(2026, 12, 14), Scope(frozenset({"cs.LG", "stat.ML"}), date(2026, 1, 1)), server.get))
    assert server.requests == [{"verb": "ListRecords", "metadataPrefix": "arXivRaw", "from": "2026-12-14"}]


SERVED = Path(__file__).parent.parent / "fixtures" / "oai" / "page.xml"
CONFIGURED = "cs.AI cs.CL cs.LG cs.CV cs.MM cs.GR cs.RO cs.IR cs.DB cs.DC cs.AR cs.PF cs.OS cs.PL cs.NI cs.SE cs.MA cs.CR"
SERVED_SCOPE = Scope(frozenset(CONFIGURED.split()), date(2026, 1, 1))


def served():
    read = read_page(SERVED.read_bytes(), SERVED_SCOPE)
    return read, {kept.id: kept for kept in read.records}


def test_a_page_as_arxiv_served_it_is_read_without_a_record_left_unread():
    read, _rows = served()
    assert (read.seen, read.deleted, read.invalid, read.token) == (27, 0, {}, None)
    assert [(kept.id, kept.version) for kept in read.records] == [
        ("2602.13214", 2),
        ("2603.11257", 3),
        ("2603.24549", 3),
        ("2605.14634", 4),
        ("2606.23531", 5),
        ("2607.25968", 2),
        ("2609.20304", 2),
        ("2612.16323", 2),
        ("2612.18756", 1),
        ("2612.18757", 1),
        ("2612.18760", 1),
        ("2612.18764", 1),
        ("2612.18768", 1),
        ("2612.18781", 1),
        ("2612.18784", 1),
        ("2612.18795", 1),
    ]
    assert {(kept.oai_datestamp, kept.source) for kept in read.records} == {(date(2026, 12, 14), "oai")}


def test_from_a_served_page_a_paper_first_submitted_too_early_or_in_no_configured_category_is_left_out():
    _read, rows = served()
    assert SERVED.read_text().count("<id>2512.07725</id>") == SERVED.read_text().count("<id>2608.18007</id>") == 1
    assert "2512.07725" not in rows
    assert "2608.18007" not in rows


def test_every_column_of_a_served_record_with_one_version():
    _read, rows = served()
    submitted = datetime(2026, 12, 11, 16, 18, 42, tzinfo=UTC)
    abstract = (
        "Many practitioners select features by thresholding their correlation with the target. "
        "However, a feature may sometimes not cross the threshold even when, after the data is split into partitions (groups), "
        "each partition has a correlation above the threshold. This could make us ignore a feature that plays a role in estimating the target. "
        "The pooled correlation can even take the opposite sign of every partition. "
        "This paper derives a condition for when this happens and experiments with 17 real datasets: "
        "8 features change sign when the partitions are pooled, at every threshold tested, "
        "and adding the partition label to a linear model lowers the test error by 1.2 to 3.4 times."
    )
    assert rows["2612.18768"] == Record(
        "2612.18768",
        1,
        submitted,
        submitted,
        date(2026, 12, 14),
        "Failure of Correlation Filters in Selecting Contributing Features",
        "Vishwa Vikas",
        abstract,
        ("cs.LG", "stat.ML"),
        "11 pages, 1 figure, 4 tables. Also available at https://doi.org/10.5281/zenodo.25035044",
        "http://creativecommons.org/licenses/by/4.0/",
        None,
        None,
        "oai",
    )


def test_a_served_record_with_several_versions_and_every_optional_field():
    _read, rows = served()
    row = rows["2603.24549"]
    assert (row.version, row.submitted, row.first_submitted) == (
        3,
        datetime(2026, 12, 11, 16, 43, 27, tzinfo=UTC),
        datetime(2026, 3, 25, 17, 24, 47, tzinfo=UTC),
    )
    assert (row.title, row.authors) == ("A Sociolinguistic Analysis of Automatic Speech Recognition Bias in Newcastle English", "Dana Serditova, Kevin Tang")
    assert row.cats == ("cs.CL", "cs.AI", "cs.CV", "cs.SD")
    assert (row.comments, row.journal_ref, row.doi) == ("60 pages, 12 figures", "Speech Communication 185 (2026), 103494", "10.1016/j.specom.2026.103494")
    assert row.license == "http://creativecommons.org/licenses/by-nc-nd/4.0/"
    assert row.abstract.startswith("Automatic Speech Recognition (ASR) systems are widely used in everyday communication, educ")
    assert "contributes directly to misrecognition.\nThe results show that phonological variation accounts for" in row.abstract
    assert (row.abstract.count("\n"), len(row.abstract)) == (1, 1804)
    assert row.abstract.endswith("attention to dialectal variation and community-based speech data.")


def test_a_served_record_whose_first_version_is_older_than_the_month_in_its_identifier():
    _read, rows = served()
    row = rows["2609.20304"]
    assert (row.version, row.first_submitted, row.submitted) == (
        2,
        datetime(2026, 7, 30, 12, 30, 16, tzinfo=UTC),
        datetime(2026, 12, 11, 16, 20, 18, tzinfo=UTC),
    )
    assert (row.comments, row.journal_ref, row.doi) == ("Accepted at AAAI 2027", None, None)
