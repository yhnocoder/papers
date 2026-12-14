import io
import json
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from axv.catalog.query import QueryError, answer, listing, open_catalog
from axv.catalog.record import Record
from axv.catalog.store import Store, base_name

BASE = base_name(date(2026, 9, 15))
FIRST = datetime(2026, 6, 2, 17, 30, tzinfo=UTC)
IMPORTED = Record(
    id="2606.01234",
    version=3,
    submitted=datetime(2026, 9, 14, 8, 0, tzinfo=UTC),
    first_submitted=FIRST,
    oai_datestamp=date(2026, 9, 15),
    title="A Title",
    authors="Ada Lovelace, Alan Turing",
    abstract="First paragraph.\nSecond paragraph.",
    cats=("cs.LG", "cs.AI"),
    comments=None,
    license=None,
    journal_ref=None,
    doi=None,
    source="kaggle",
)
REVISED = replace(IMPORTED, version=4, submitted=datetime(2026, 12, 13, 9, 0, tzinfo=UTC), oai_datestamp=date(2026, 12, 14), source="oai")
FRESH = replace(
    IMPORTED,
    id="2612.20001",
    version=1,
    submitted=datetime(2026, 12, 13, 23, 30, tzinfo=UTC),
    first_submitted=datetime(2026, 12, 13, 23, 30, tzinfo=UTC),
    oai_datestamp=date(2026, 12, 14),
    source="oai",
)
FRESH_AGAIN = replace(FRESH, version=2, submitted=datetime(2026, 12, 15, 10, 0, tzinfo=UTC), oai_datestamp=date(2026, 12, 16))


@pytest.fixture
def catalog(tmp_path):
    store = Store(tmp_path)
    store.add(BASE, [IMPORTED])
    store.add("data/daily/2026-12-14-1.parquet", [REVISED, FRESH])
    store.add("data/daily/2026-12-16-1.parquet", [FRESH_AGAIN])
    store.add("data/2026-12.parquet", [REVISED, FRESH, FRESH_AGAIN])
    return open_catalog(store.data_files())


def asked(catalog, query, layout):
    stream = io.StringIO()
    answer(catalog, query, layout, stream)
    return stream.getvalue()


def listed(catalog, day, kind):
    stream = io.StringIO()
    query, parameters = listing(day, kind)
    answer(catalog, query, "jsonl", stream, parameters)
    return [(row["id"], row["version"], row["kind"]) for row in map(json.loads, stream.getvalue().splitlines())]


def test_a_day_is_listed_by_its_oai_datestamp_and_by_kind(catalog):
    assert listed(catalog, date(2026, 12, 14), "new") == [("2612.20001", 1, "new")]
    assert listed(catalog, date(2026, 12, 14), "replacement") == [("2606.01234", 4, "replacement")]
    assert listed(catalog, date(2026, 12, 14), "all") == [("2606.01234", 4, "replacement"), ("2612.20001", 1, "new")]
    assert listed(catalog, date(2026, 12, 15), "all") == []


def test_a_listed_day_grows_when_a_later_file_brings_rows_of_that_day(tmp_path):
    store = Store(tmp_path)
    store.add("data/daily/2026-12-14-1.parquet", [FRESH])
    assert listed(open_catalog(store.data_files()), date(2026, 12, 14), "new") == [("2612.20001", 1, "new")]
    store.add("data/daily/2026-12-15-1.parquet", [replace(FRESH, id="2612.20002")])
    assert listed(open_catalog(store.data_files()), date(2026, 12, 14), "new") == [("2612.20001", 1, "new"), ("2612.20002", 1, "new")]


def test_every_version_is_one_row_even_when_it_sits_in_two_files(catalog):
    listed = asked(catalog, "select id, version, kind from catalog order by id, version", "jsonl")
    assert [json.loads(line) for line in listed.splitlines()] == [
        {"id": "2606.01234", "version": 3, "kind": "new"},
        {"id": "2606.01234", "version": 4, "kind": "replacement"},
        {"id": "2612.20001", "version": 1, "kind": "new"},
        {"id": "2612.20001", "version": 2, "kind": "replacement"},
    ]


def test_the_new_papers_of_a_day_are_one_query(catalog):
    assert asked(catalog, "select id from catalog where kind = 'new' and oai_datestamp = '2026-12-14'", "csv") == "id\n2612.20001\n"


def test_jsonl_carries_every_column_with_times_in_utc(catalog):
    row = json.loads(asked(catalog, "select * from catalog where id = '2612.20001' and version = 1", "jsonl"))
    assert row == {
        "id": "2612.20001",
        "version": 1,
        "submitted": "2026-12-13T23:30:00+00:00",
        "first_submitted": "2026-12-13T23:30:00+00:00",
        "oai_datestamp": "2026-12-14",
        "title": "A Title",
        "authors": "Ada Lovelace, Alan Turing",
        "abstract": "First paragraph.\nSecond paragraph.",
        "cats": ["cs.LG", "cs.AI"],
        "comments": None,
        "license": None,
        "journal_ref": None,
        "doi": None,
        "source": "oai",
        "kind": "new",
    }


def test_dates_are_reckoned_in_utc(catalog):
    assert asked(catalog, "select submitted::date as day from catalog where id = '2612.20001' and version = 1", "csv") == "day\n2026-12-13\n"


def test_csv_has_a_header_and_writes_lists_as_json_and_missing_values_as_empty(catalog):
    text = asked(catalog, "select id, version, cats, comments, submitted, abstract from catalog where version = 4", "csv")
    header = "id,version,cats,comments,submitted,abstract\n"
    assert text == header + '2606.01234,4,"[""cs.LG"", ""cs.AI""]",,2026-12-13T09:00:00+00:00,"First paragraph.\nSecond paragraph."\n'


def test_a_query_without_rows_gives_no_lines_in_jsonl_and_csv(catalog):
    assert asked(catalog, "select id from catalog where version = 99", "jsonl") == ""
    assert asked(catalog, "select id from catalog where version = 99", "csv") == ""


def test_table_is_a_drawing_with_the_column_names(catalog):
    drawn = asked(catalog, "select id, kind from catalog order by id, version", "table")
    assert "id" in drawn
    assert "kind" in drawn
    assert drawn.count("2606.01234") == 2


@pytest.mark.parametrize("layout", ["table", "jsonl", "csv"])
def test_a_query_that_cannot_run_is_reported_as_such(catalog, layout):
    with pytest.raises(QueryError, match="nowhere"):
        asked(catalog, "select * from nowhere", layout)


def test_a_file_path_with_a_quote_in_it_is_read(tmp_path):
    store = Store(tmp_path / "it's here")
    store.add(BASE, [IMPORTED])
    assert asked(open_catalog(store.data_files()), "select count(*) as papers from catalog", "csv") == "papers\n1\n"


def test_a_damaged_data_file_is_reported_when_the_catalog_is_opened(tmp_path):
    (tmp_path / "base.parquet").write_text("not parquet")
    with pytest.raises(QueryError, match="the data files of the catalog cannot be read"):
        open_catalog([tmp_path / "base.parquet"])


def test_of_two_copies_of_a_version_the_one_with_the_earlier_datestamp_is_kept(tmp_path):
    store = Store(tmp_path)
    touched = replace(FRESH, oai_datestamp=date(2026, 12, 17), title="Retitled")
    store.add("data/daily/2026-12-14-2.parquet", [touched])
    store.add("data/daily/2026-12-14-1.parquet", [FRESH])
    store.add("data/daily/2026-12-17-1.parquet", [touched])
    catalog = open_catalog(store.data_files())
    assert asked(catalog, "select oai_datestamp, title from catalog", "csv") == "oai_datestamp,title\n2026-12-14,A Title\n"
    assert listed(catalog, date(2026, 12, 17), "all") == []
