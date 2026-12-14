from dataclasses import replace
from datetime import UTC, date, datetime

from axv.catalog.harvest import harvested
from axv.catalog.oai import Page
from axv.catalog.record import Record

KNOWN = Record(
    id="2606.01234",
    version=3,
    submitted=datetime(2026, 12, 14, 9, 0, tzinfo=UTC),
    first_submitted=datetime(2026, 6, 2, 17, 30, tzinfo=UTC),
    oai_datestamp=date(2026, 12, 15),
    title="A Title",
    authors="Ada Lovelace",
    abstract="An abstract.",
    cats=("cs.LG",),
    comments=None,
    license=None,
    journal_ref=None,
    doi=None,
    source="oai",
)
UNKNOWN = replace(KNOWN, id="2612.20001", version=1, first_submitted=KNOWN.submitted)
HELD = {"2606.01234": {2}}


def one_page(*records, seen=None, deleted=0, invalid=None):
    return Page(len(records) if seen is None else seen, deleted, list(records), invalid or {}, None)


def test_a_paper_the_catalog_lacks_is_new_and_a_higher_version_of_a_known_one_is_a_replacement():
    result = harvested([one_page(UNKNOWN, KNOWN)], HELD)
    assert result.records == [KNOWN, UNKNOWN]
    assert result.written == {"2026-12-15": {"new": 1, "replacement": 1}}


def test_a_version_the_catalog_holds_is_not_written_again():
    result = harvested([one_page(replace(KNOWN, version=2, title="Retitled"))], HELD)
    assert (result.records, result.written, result.invalid, result.seen) == ([], {}, {}, 1)


def test_rows_are_counted_under_their_own_datestamp_in_date_order():
    late = replace(UNKNOWN, id="2612.10001", oai_datestamp=date(2026, 12, 14))
    result = harvested([one_page(UNKNOWN, KNOWN), one_page(late)], HELD)
    assert list(result.written.items()) == [("2026-12-14", {"new": 1, "replacement": 0}), ("2026-12-15", {"new": 1, "replacement": 1})]


def test_a_record_met_on_two_pages_is_written_once():
    result = harvested([one_page(UNKNOWN), one_page(UNKNOWN, KNOWN)], HELD)
    assert (result.pages, result.seen, result.records) == (2, 3, [KNOWN, UNKNOWN])


def test_two_versions_of_an_unknown_paper_in_one_run_are_one_new_and_one_replacement():
    result = harvested([one_page(UNKNOWN), one_page(replace(UNKNOWN, version=2))], HELD)
    assert [(record.id, record.version) for record in result.records] == [("2612.20001", 1), ("2612.20001", 2)]
    assert result.written == {"2026-12-15": {"new": 1, "replacement": 1}}


def test_a_version_lower_than_a_held_one_is_reported_and_not_written():
    result = harvested([one_page(replace(KNOWN, version=1))], HELD)
    assert (result.records, result.written) == ([], {})
    assert result.invalid == {"2606.01234v1": ["version is lower than one the catalog already holds"]}


def test_the_counts_and_the_invalid_records_of_all_pages_are_summed():
    pages = [
        one_page(UNKNOWN, seen=1300, deleted=2, invalid={"2606.00001v1": ["title is empty"]}),
        one_page(seen=143, deleted=1, invalid={"2606.00002v1": ["cats is empty"]}),
    ]
    result = harvested(pages, HELD)
    assert (result.pages, result.seen, result.deleted) == (2, 1443, 3)
    assert result.invalid == {"2606.00001v1": ["title is empty"], "2606.00002v1": ["cats is empty"]}


def test_nothing_read_is_nothing_written():
    result = harvested([one_page()], HELD)
    assert (result.pages, result.seen, result.records, result.written) == (1, 0, [], {})
