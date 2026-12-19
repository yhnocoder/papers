from pathlib import Path

from axv.pipeline.runtime.runs import located, recorded

DATA = Path("/Users/zach/Projects/papers/data")
MOVED = Path("/Volumes/backup/papers/data")
RUN = "recall/runs/date-2026-12-10/20261217T023543Z"


def test_a_path_inside_the_data_folder_is_kept_relative_to_it_and_found_again_wherever_the_folder_is():
    assert recorded(DATA / RUN, DATA) == RUN
    assert located(RUN, DATA) == DATA / RUN
    assert located(RUN, MOVED) == MOVED / RUN


def test_a_path_outside_the_data_folder_is_kept_whole():
    taste = Path("/Users/zach/Projects/papers/taste.md")
    assert recorded(taste, DATA) == str(taste)
    beside = Path(f"{DATA}-old/{RUN}")
    assert recorded(beside, DATA) == str(beside)
    assert located(str(taste), MOVED) == taste


def test_a_whole_path_recorded_before_paths_were_kept_relative_is_read_as_it_is():
    assert located(f"{DATA}/{RUN}", MOVED) == DATA / RUN
