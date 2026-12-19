import json
import re
from dataclasses import replace
from datetime import UTC, date, datetime

import pyarrow.parquet as pq
import pytest

from axv.catalog.record import Record
from axv.catalog.store import SCHEMA, Holding, Store, StoreError, base_name

BASE = base_name(date(2026, 9, 15))
FIRST = datetime(2026, 6, 2, 17, 30, tzinfo=UTC)
REVISED = datetime(2026, 9, 14, 8, 0, tzinfo=UTC)
NEW = Record(
    id="2606.01234",
    version=1,
    submitted=FIRST,
    first_submitted=FIRST,
    oai_datestamp=date(2026, 6, 4),
    title="A Title",
    authors="Ada Lovelace, Alan Turing",
    abstract="First paragraph.\nSecond paragraph.",
    cats=("cs.LG", "cs.AI"),
    comments=None,
    license="http://creativecommons.org/licenses/by/4.0/",
    journal_ref=None,
    doi=None,
    source="kaggle",
)
REPLACEMENT = replace(NEW, version=3, submitted=REVISED, oai_datestamp=date(2026, 9, 15), comments="12 pages", source="oai")
EARLIER = replace(NEW, id="2606.00007")


def test_a_data_file_holds_the_records_in_the_declared_columns_ordered_by_id_and_version(tmp_path):
    Store(tmp_path / "catalog").add(BASE, [REPLACEMENT, NEW, EARLIER])
    table = pq.read_table(tmp_path / "catalog" / BASE)
    assert table.schema.equals(SCHEMA)
    assert [(row["id"], row["version"]) for row in table.to_pylist()] == [("2606.00007", 1), ("2606.01234", 1), ("2606.01234", 3)]
    assert table.to_pylist()[2] == {
        "id": "2606.01234",
        "version": 3,
        "submitted": REVISED,
        "first_submitted": FIRST,
        "oai_datestamp": date(2026, 9, 15),
        "title": "A Title",
        "authors": "Ada Lovelace, Alan Turing",
        "abstract": "First paragraph.\nSecond paragraph.",
        "cats": ["cs.LG", "cs.AI"],
        "comments": "12 pages",
        "license": "http://creativecommons.org/licenses/by/4.0/",
        "journal_ref": None,
        "doi": None,
        "source": "oai",
    }


def test_a_data_file_in_a_subfolder_is_written_and_nothing_partial_is_left(tmp_path):
    Store(tmp_path).add("data/daily/2026-12-14-1.parquet", [NEW])
    assert sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*")) == ["data", "data/daily", "data/daily/2026-12-14-1.parquet"]


def test_a_data_file_is_never_written_twice(tmp_path):
    store = Store(tmp_path)
    store.add(BASE, [NEW])
    with pytest.raises(StoreError, match="a data file is never written twice"):
        store.add(BASE, [NEW, EARLIER])
    assert pq.read_table(tmp_path / BASE).num_rows == 1


def test_state_is_kept_as_readable_json_and_can_be_replaced(tmp_path):
    store = Store(tmp_path / "catalog")
    assert store.read_state() is None
    store.write_state({"oai_last_datestamp": "2026-12-11", "note": "摘要"})
    store.write_state({"oai_last_datestamp": "2026-12-14"})
    assert store.read_state() == {"oai_last_datestamp": "2026-12-14"}
    assert json.loads((tmp_path / "catalog" / "state.json").read_text()) == {"oai_last_datestamp": "2026-12-14"}
    assert [path.name for path in (tmp_path / "catalog").iterdir()] == ["state.json"]


def filled(tmp_path, *names):
    for name in names:
        path = tmp_path.joinpath(name)
        if name.endswith("/"):
            path.mkdir(parents=True)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("")
    return Store(tmp_path)


@pytest.mark.parametrize(
    ("names", "holding"),
    [
        ([], Holding.NOTHING),
        (["state.json"], Holding.CATALOG),
        (["data/base-2026-12-11.parquet"], Holding.CATALOG),
        (
            ["state.json", "data/base-2026-12-11.parquet", "data/2026-12.parquet", "data/daily/2026-12-14-1.parquet", "data/daily/2026-12-14-2.parquet"],
            Holding.CATALOG,
        ),
        (["data/base-2026-12-11.parquet.partial"], Holding.CATALOG),
        (["data/"], Holding.CATALOG),
        (["base.parquet"], Holding.OTHER),
        (["daily/2026-12-14-1.parquet"], Holding.OTHER),
        (["data/notes.txt"], Holding.OTHER),
        (["data/daily/"], Holding.CATALOG),
        (["state.json", "notes.txt"], Holding.OTHER),
        (["data/daily/notes.txt"], Holding.OTHER),
        (["other/2026-12-14.parquet"], Holding.OTHER),
        (["data/daily/deeper/2026-12-14.parquet"], Holding.OTHER),
        ([".DS_Store"], Holding.OTHER),
    ],
)
def test_what_a_folder_holds(tmp_path, names, holding):
    assert filled(tmp_path, *names).holding() is holding


def test_a_folder_that_does_not_exist_holds_nothing_and_a_file_in_its_place_is_something_else(tmp_path):
    assert Store(tmp_path / "absent").holding() is Holding.NOTHING
    (tmp_path / "file").write_text("")
    assert Store(tmp_path / "file").holding() is Holding.OTHER


def test_what_is_held_is_every_version_of_every_file_and_the_latest_datestamp(tmp_path):
    store = Store(tmp_path / "catalog")
    assert (store.held().versions, store.held().latest_datestamp) == ({}, None)
    store.add(BASE, [NEW, replace(NEW, id="2606.01235")])
    store.add("data/daily/2026-09-15-1.parquet", [REPLACEMENT])
    store.add("data/2026-09.parquet", [REPLACEMENT])
    assert store.held().versions == {"2606.01234": {1, 3}, "2606.01235": {1}}
    assert store.held().latest_datestamp == date(2026, 9, 15)


def test_the_daily_file_of_a_day_gets_a_number_from_its_second_run_on(tmp_path):
    store = Store(tmp_path / "catalog")
    assert store.daily_name(date(2026, 12, 14)) == "data/daily/2026-12-14-1.parquet"
    store.add("data/daily/2026-12-14-1.parquet", [NEW])
    assert store.daily_name(date(2026, 12, 14)) == "data/daily/2026-12-14-2.parquet"
    store.add("data/daily/2026-12-14-2.parquet", [REPLACEMENT])
    assert store.daily_name(date(2026, 12, 14)) == "data/daily/2026-12-14-3.parquet"
    assert store.daily_name(date(2026, 12, 15)) == "data/daily/2026-12-15-1.parquet"


def test_a_damaged_data_file_is_named(tmp_path):
    store = Store(tmp_path / "catalog")
    store.add(BASE, [NEW])
    (tmp_path / "catalog" / "data" / "daily").mkdir()
    (tmp_path / "catalog" / "data" / "daily" / "2026-12-14-1.parquet").write_text("not parquet")
    with pytest.raises(StoreError, match=r"data/daily/2026-12-14-1\.parquet cannot be read as a data file of the catalog"):
        store.held()


def unfinished_while(store, name, meanwhile):
    with store.writing(name) as partial:
        meanwhile(partial)


def test_a_finished_file_is_never_replaced_by_another_writer(tmp_path):
    store = Store(tmp_path)

    def another_finishes(later):
        later.write_bytes(b"the later writer")
        store.add(BASE, [NEW])

    with pytest.raises(StoreError, match="already exists; a data file is never written twice"):
        unfinished_while(store, BASE, another_finishes)
    assert pq.read_table(tmp_path / BASE).to_pylist()[0]["id"] == NEW.id
    assert [path.name for path in (tmp_path / "data").iterdir()] == [BASE.removeprefix("data/")]


def test_two_writers_of_the_same_file_do_not_share_their_unfinished_file(tmp_path):
    store = Store(tmp_path / "catalog")
    name = "data/daily/2026-12-14-1.parquet"

    def another_finishes(second):
        with store.writing(name) as first:
            first.write_bytes(b"the first writer")
            second.write_bytes(b"the second writer")

    with pytest.raises(StoreError, match="a data file is never written twice"):
        unfinished_while(store, name, another_finishes)
    assert (tmp_path / "catalog" / name).read_bytes() == b"the first writer"
    assert [path.name for path in (tmp_path / "catalog" / "data" / "daily").iterdir()] == ["2026-12-14-1.parquet"]


@pytest.mark.parametrize(
    "name",
    [
        "data/base-2026-12-11.bak.parquet",
        "data/base-2026-12-11.parquet.bak",
        "data/base.parquet",
        "data/copy of 2026-12.parquet",
        "data/daily/2026-12-14.parquet",
        "data/daily/2026-12-14-0.parquet",
        "data/daily/2026-12.parquet",
        "data/2026-12-14-1.parquet",
        "data/old/base-2026-12-11.parquet",
        "data/daily/deeper/2026-12-14-1.parquet",
    ],
)
def test_a_parquet_file_under_data_with_a_name_the_catalog_does_not_use_stops_every_reading(tmp_path, name):
    store = Store(tmp_path / "catalog")
    store.add(BASE, [NEW])
    stray = tmp_path / "catalog" / name
    stray.parent.mkdir(parents=True, exist_ok=True)
    stray.write_bytes((tmp_path / "catalog" / BASE).read_bytes())
    with pytest.raises(StoreError, match=re.escape(f"{stray} is not a data file of the catalog")):
        store.data_files()
    with pytest.raises(StoreError, match="move it out of"):
        store.held()


def test_files_that_have_nothing_to_do_with_parquet_and_unfinished_files_are_left_alone(tmp_path):
    store = Store(tmp_path / "catalog")
    store.add(BASE, [NEW])
    store.add("data/daily/2026-12-14-1.parquet", [REPLACEMENT])
    store.add("data/2026-12.parquet", [REPLACEMENT])
    for name in ("data/.DS_Store", "data/daily/.DS_Store", "data/notes.txt", "data/daily/2026-12-14-2.parquet.0af3.partial"):
        (tmp_path / "catalog" / name).write_text("")
    assert [path.relative_to(tmp_path / "catalog").as_posix() for path in store.data_files()] == [
        "data/2026-12.parquet",
        BASE,
        "data/daily/2026-12-14-1.parquet",
    ]


def test_a_file_cannot_be_written_under_a_name_that_would_not_be_read(tmp_path):
    store = Store(tmp_path / "catalog")
    for name in ("data/base.parquet", "data/daily/2026-12-14.parquet", "base-2026-12-11.parquet", "data/daily/today-1.parquet"):
        with pytest.raises(StoreError, match="is not a data file of the catalog"):
            store.add(name, [NEW])
    assert not (tmp_path / "catalog").exists()


def test_the_base_file_is_named_after_the_latest_day_it_holds():
    assert base_name(date(2026, 12, 11)) == "data/base-2026-12-11.parquet"
