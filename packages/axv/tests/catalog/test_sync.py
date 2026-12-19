import pytest

from axv.catalog.sync import Pull, SyncError, pull_plan, push_plan

BASE = "data/base-2026-12-11.parquet"
MONDAY = "data/daily/2026-12-14-1.parquet"
TUESDAY = "data/daily/2026-12-15-1.parquet"
PLACE = "bucket/v2026-12-14"
FOLDER = "/home/catalog"


def test_pull_keeps_and_names_what_only_the_local_folder_holds():
    plan = pull_plan({BASE: 100}, {BASE: 100, TUESDAY: 11, MONDAY: 10}, PLACE)
    assert plan == Pull({}, 1, [MONDAY, TUESDAY], state=False)


@pytest.mark.parametrize("name", ["data/base.parquet", "notes.txt", "data/daily/2026-12-14.parquet", "data/base-2026-12-11.parquet.bak"])
def test_pull_stops_when_the_remote_holds_a_file_a_catalog_does_not_have(name):
    with pytest.raises(SyncError, match=f"do not belong to a catalog: {name}$"):
        pull_plan({BASE: 100, name: 1}, {}, PLACE)


def test_push_stops_when_the_remote_holds_a_file_a_catalog_does_not_have():
    with pytest.raises(SyncError, match=r"do not belong to a catalog: notes\.txt$"):
        push_plan({BASE: 100}, {"notes.txt": 1}, PLACE, FOLDER)
