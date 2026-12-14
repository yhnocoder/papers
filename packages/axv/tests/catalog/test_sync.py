import pytest

from axv.catalog.sync import Pull, Push, SyncError, pull_plan, push_plan

BASE = "data/base-2026-12-11.parquet"
MONDAY = "data/daily/2026-12-14-1.parquet"
TUESDAY = "data/daily/2026-12-15-1.parquet"
PLACE = "bucket/v2026-12-14"


def test_pull_takes_the_data_files_the_local_folder_lacks_and_always_the_state():
    plan = pull_plan({"state.json": 9, BASE: 100, MONDAY: 10, TUESDAY: 11}, {BASE: 100}, PLACE)
    assert plan == Pull({MONDAY: 10, TUESDAY: 11}, 1, [], state=True)


def test_pull_of_a_complete_copy_takes_no_data_file():
    assert pull_plan({"state.json": 9, BASE: 100}, {BASE: 100}, PLACE) == Pull({}, 1, [], state=True)


def test_pull_keeps_and_names_what_only_the_local_folder_holds():
    plan = pull_plan({BASE: 100}, {BASE: 100, TUESDAY: 11, MONDAY: 10}, PLACE)
    assert plan == Pull({}, 1, [MONDAY, TUESDAY], state=False)


def test_pull_stops_when_a_file_differs_between_the_two_sides():
    with pytest.raises(SyncError, match=f"differ between {PLACE} and the local folder.*: {MONDAY}$"):
        pull_plan({BASE: 100, MONDAY: 10}, {BASE: 100, MONDAY: 12}, PLACE)


def test_pull_stops_when_the_remote_holds_nothing():
    with pytest.raises(SyncError, match=f"{PLACE} holds no catalog"):
        pull_plan({}, {BASE: 100}, PLACE)


@pytest.mark.parametrize("name", ["data/base.parquet", "notes.txt", "data/daily/2026-12-14.parquet", "data/base-2026-12-11.parquet.bak"])
def test_pull_stops_when_the_remote_holds_a_file_a_catalog_does_not_have(name):
    with pytest.raises(SyncError, match=f"do not belong to a catalog: {name}$"):
        pull_plan({BASE: 100, name: 1}, {}, PLACE)


FOLDER = "/home/catalog"


def test_push_takes_the_data_files_the_remote_lacks():
    assert push_plan({BASE: 100, MONDAY: 10, TUESDAY: 11}, {"state.json": 9, BASE: 100}, PLACE, FOLDER) == Push({MONDAY: 10, TUESDAY: 11}, 1)
    assert push_plan({BASE: 100, MONDAY: 10}, {}, PLACE, FOLDER) == Push({BASE: 100, MONDAY: 10}, 0)
    assert push_plan({BASE: 100}, {"state.json": 9, BASE: 100}, PLACE, FOLDER) == Push({}, 1)


def test_push_stops_when_the_local_folder_is_not_the_whole_catalog():
    with pytest.raises(SyncError, match=f"{FOLDER} lacks files that {PLACE} holds, so it is not the whole catalog: {MONDAY}. Run axv catalog pull first$"):
        push_plan({BASE: 100, TUESDAY: 11}, {BASE: 100, MONDAY: 10}, PLACE, FOLDER)


def test_push_stops_when_a_file_differs_or_the_remote_holds_something_else_or_there_is_nothing_to_push():
    with pytest.raises(SyncError, match=f"differ between {PLACE} and the local folder.*: {BASE}$"):
        push_plan({BASE: 100, MONDAY: 10}, {BASE: 101}, PLACE, FOLDER)
    with pytest.raises(SyncError, match=r"do not belong to a catalog: notes\.txt$"):
        push_plan({BASE: 100}, {"notes.txt": 1}, PLACE, FOLDER)
    with pytest.raises(SyncError, match=f"{FOLDER} holds no catalog$"):
        push_plan({}, {BASE: 100}, PLACE, FOLDER)
