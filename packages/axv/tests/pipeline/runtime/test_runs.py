from pathlib import Path

from axv.pipeline.runtime.runs import located, recorded, reference, referenced

DATA = Path("/srv/papers/data")
MOVED = Path("/Volumes/backup/papers/data")
RUN = "recall/runs/date-2026-12-11/20261217T023543Z"


def test_a_path_inside_the_data_folder_is_kept_relative_to_it_and_found_again_wherever_the_folder_is():
    assert recorded(DATA / RUN, DATA) == RUN
    assert located(RUN, DATA) == DATA / RUN
    assert located(RUN, MOVED) == MOVED / RUN


def test_a_path_outside_the_data_folder_is_kept_whole():
    taste = Path("/srv/papers/taste.md")
    assert recorded(taste, DATA) == str(taste)
    beside = Path(f"{DATA}-old/{RUN}")
    assert recorded(beside, DATA) == str(beside)
    assert located(str(taste), MOVED) == taste


def test_a_whole_path_recorded_before_paths_were_kept_relative_is_read_as_it_is():
    assert located(f"{DATA}/{RUN}", MOVED) == DATA / RUN


def test_a_run_is_named_by_its_stage_its_day_and_its_name_and_found_again_by_any_of_the_three_ways_it_was_ever_recorded():
    named = "recall/date-2026-12-11/20261217T023543Z"
    assert reference(DATA / RUN, DATA) == named
    assert referenced(named, MOVED) == MOVED / RUN
    assert referenced(RUN, MOVED) == MOVED / RUN
    assert referenced(f"{DATA}/{RUN}", MOVED) == DATA / RUN


def test_a_run_outside_the_data_folder_is_named_by_its_whole_path():
    beside = Path(f"{DATA}-old/{RUN}")
    assert reference(beside, DATA) == str(beside)
    assert referenced(str(beside), MOVED) == beside


def test_a_whole_path_another_machine_recorded_is_read_as_the_same_run_in_this_data_folder_when_it_is_there(tmp_path):
    (tmp_path / RUN).mkdir(parents=True)
    assert referenced(f"{DATA}/{RUN}", tmp_path) == tmp_path / RUN
