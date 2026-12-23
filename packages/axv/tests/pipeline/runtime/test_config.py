import re

import pytest
from support.configs import in_repo, placed

from axv.common.config import ConfigError
from axv.pipeline.flow import FLOW
from axv.pipeline.runtime.config import read_settings


def test_main_text_defaults_to_fourteen_papers_without_a_character_limit(tmp_path):
    step = read_settings(None, in_repo(tmp_path), FLOW).steps["main-text"]
    assert step.model == "sonnet"
    assert step.sizes == {"chunk_size": 14, "chunk_chars": None}


def test_curate_chunks_its_candidates_by_its_own_sizes_and_not_by_those_of_main_text(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text("[recall.main-text]\nchunk_size = 3\n\n[curate]\nchunk_size = 1\n")
    steps = read_settings(None, in_repo(tmp_path), FLOW).steps
    assert (steps["main-text"].sizes["chunk_size"], steps["curate"].sizes["chunk_size"]) == (3, 1)
    assert steps["curate"].sizes["chunk_chars"] == 420_000


@pytest.mark.parametrize(
    ("written", "named"),
    [
        ('[recall]\ndir = "data/recall"\nconcurrency = 9\nquiet_after = 5\ntaste = "taste.md"\n', "[recall] has no setting dir, concurrency, quiet_after"),
        ("[recall.main_text]\nchunk_size = 3\n", "[recall] has no setting main_text"),
        ("[recall.main-text]\npage_size = 3\n", "[recall.main-text] has no setting page_size"),
        ("[curate]\nconcurency = 2\n", "[curate] has no setting concurency"),
        ("[pipeline]\nmodel = 'opus'\n", "[pipeline] has no setting model"),
        ("[translate]\ntaste = 'taste.md'\n", "[translate] has no setting taste"),
    ],
)
def test_a_setting_that_axv_does_not_read_is_named_instead_of_being_ignored(tmp_path, written, named):
    placed(tmp_path, "repo", "axv.toml").write_text(written)
    with pytest.raises(ConfigError, match=re.escape(named)):
        read_settings(None, in_repo(tmp_path), FLOW)
