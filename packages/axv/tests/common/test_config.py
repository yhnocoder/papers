import re
import tomllib
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest
from support import offline

from axv.catalog.config import Scope, local_directory, read_bucket, read_scope
from axv.common.config import ConfigError, find_config
from axv.papers.config import cache_folder
from axv.pipeline.flow import FLOW
from axv.pipeline.runtime.config import read_settings

FOLDERS = {"catalog": (local_directory, Path("catalog") / "v2026-12-14"), "papers": (cache_folder, Path("papers"))}
of_each_part = pytest.mark.parametrize("part", FOLDERS)
SHARED = "catalog"
EXAMPLE = Path(__file__).parents[2] / "axv.example.toml"
SHIPPED = Path(__file__).parents[4] / "axv.toml"


def folder_of(part, named, config, environment):
    return FOLDERS[part][0](named, config, environment)


def environment(tmp_path, variables=None):
    return offline.environment(tmp_path / "repo" / "packages" / "axv", tmp_path / "home", variables=variables or {})


def placed(tmp_path, *parts):
    path = tmp_path.joinpath(*parts)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("")
    return path


def test_the_named_file_wins_over_everything_else(tmp_path):
    named = placed(tmp_path, "elsewhere", "mine.toml")
    placed(tmp_path, "from-variable.toml")
    placed(tmp_path, "repo", "packages", "axv", "axv.toml")
    assert find_config(named, environment(tmp_path, {"AXV_CONFIG": str(tmp_path / "from-variable.toml")})) == named


def test_a_named_file_may_be_relative_to_the_working_directory(tmp_path):
    named = placed(tmp_path, "repo", "packages", "axv", "local.toml")
    assert find_config(named.relative_to(named.parent), environment(tmp_path)) == named


def test_the_variable_wins_over_files_that_are_found(tmp_path):
    from_variable = placed(tmp_path, "from-variable.toml")
    placed(tmp_path, "repo", "axv.toml")
    assert find_config(None, environment(tmp_path, {"AXV_CONFIG": str(from_variable)})) == from_variable


@pytest.mark.parametrize("named", [True, False])
def test_a_file_asked_for_by_name_must_exist(tmp_path, named):
    missing = tmp_path / "missing.toml"
    placed(tmp_path, "repo", "axv.toml")
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        find_config(missing if named else None, environment(tmp_path, {} if named else {"AXV_CONFIG": str(missing)}))


def test_the_nearest_file_at_or_above_the_working_directory_is_used(tmp_path):
    placed(tmp_path, "axv.toml")
    nearer = placed(tmp_path, "repo", "axv.toml")
    placed(tmp_path, "home", ".config", "axv.toml")
    assert find_config(None, environment(tmp_path)) == nearer
    nearest = placed(tmp_path, "repo", "packages", "axv", "axv.toml")
    assert find_config(None, environment(tmp_path)) == nearest


def test_the_file_under_the_home_folder_is_the_last_resort(tmp_path):
    fallback = placed(tmp_path, "home", ".config", "axv.toml")
    assert find_config(None, environment(tmp_path)) == fallback


def test_finding_nothing_says_where_it_looked(tmp_path):
    with pytest.raises(
        ConfigError, match=r"no axv.toml in .*packages/axv or any folder above it, nor at .*home/.config/axv.toml; pass --config or set AXV_CONFIG"
    ):
        find_config(None, environment(tmp_path))


def test_the_folder_named_on_the_command_line_wins(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "data/kept"\n')
    assert folder_of(SHARED, Path("here"), None, environment(tmp_path)) == tmp_path / "repo" / "packages" / "axv" / "here"


def test_the_configured_folder_is_relative_to_the_config_file(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "data/kept"\n')
    assert folder_of(SHARED, None, None, environment(tmp_path)) == tmp_path / "repo" / "data" / "kept"


def test_the_configured_folder_may_be_absolute(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "{tmp_path / "elsewhere"}"\n')
    assert folder_of(SHARED, None, None, environment(tmp_path)) == tmp_path / "elsewhere"


@pytest.mark.parametrize("config", [None, "", f"[{SHARED}]\ncategories = []\n", "[other]\ndir = 'x'\n"])
def test_without_a_configured_folder_the_cache_is_used(tmp_path, config):
    if config is not None:
        placed(tmp_path, "repo", "axv.toml").write_text(config)
    assert folder_of(SHARED, None, None, environment(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / FOLDERS[SHARED][1]


@of_each_part
def test_each_part_takes_the_folder_named_the_config_named_and_the_cache_of_the_environment(tmp_path, part):
    named_config = placed(tmp_path, "elsewhere", "chosen.toml")
    named_config.write_text(f'[{part}]\ndir = "kept"\n')
    assert folder_of(part, Path("here"), named_config, environment(tmp_path)) == tmp_path / "repo" / "packages" / "axv" / "here"
    assert folder_of(part, None, named_config, environment(tmp_path)) == tmp_path / "elsewhere" / "kept"
    assert folder_of(part, None, None, environment(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / FOLDERS[part][1]


def test_a_folder_configured_for_one_part_is_not_used_for_the_other(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text('[catalog]\ndir = "data/catalog"\n')
    assert cache_folder(None, None, environment(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / "papers"
    assert local_directory(None, None, environment(tmp_path)) == tmp_path / "repo" / "data" / "catalog"


@pytest.mark.parametrize("value", ["3", '""', '"  "', '["a"]'])
def test_a_configured_folder_that_is_not_a_path_is_refused(tmp_path, value):
    placed(tmp_path, "repo", "axv.toml").write_text(f"[{SHARED}]\ndir = {value}\n")
    with pytest.raises(ConfigError, match=re.escape(f"axv.toml: [{SHARED}] dir must be a folder path")):
        folder_of(SHARED, None, None, environment(tmp_path))


def test_a_config_named_for_its_folder_must_exist(tmp_path):
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        folder_of(SHARED, None, tmp_path / "missing.toml", environment(tmp_path))


def test_the_example_is_read_as_a_config():
    assert read_scope(EXAMPLE) == Scope(read_scope(SHIPPED).categories, date(2026, 1, 1))
    assert read_bucket(EXAMPLE) == "dailypapers-catalog"


@of_each_part
def test_the_example_names_the_folder_that_is_used_when_none_is_configured(tmp_path, part):
    at_home = replace(environment(tmp_path), home=Path.home())
    assert folder_of(part, None, EXAMPLE, at_home) == folder_of(part, None, None, at_home)


def test_the_example_names_the_recall_settings_that_are_used_when_none_are_configured(tmp_path):
    at_home = replace(environment(tmp_path), home=Path.home())
    assert read_settings(EXAMPLE, at_home, FLOW) == read_settings(None, at_home, FLOW)


def test_the_example_holds_only_settings_that_axv_reads():
    settings = tomllib.loads(EXAMPLE.read_text())
    assert {part: sorted(held) for part, held in settings.items()} == {
        "catalog": ["categories", "dir", "remote", "start"],
        "papers": ["dir"],
        "pipeline": ["concurrency", "dir", "quiet_after"],
        "recall": ["abstract", "main-text", "model"],
        "curate": ["chunk_chars", "chunk_size", "model", "timeout"],
        "reading": ["featured_model", "interested_model", "timeout"],
        "translate": ["timeout"],
        "compose": ["abstracts_model", "chunk_size", "editing_model", "related_model", "timeout"],
    }
    assert sorted(settings["catalog"]["remote"]) == ["bucket"]
    assert {step: sorted(settings["recall"][step]) for step in ("abstract", "main-text")} == {
        "abstract": ["chunk_size", "page_size", "timeout"],
        "main-text": ["chunk_chars", "chunk_size", "timeout"],
    }


def test_curate_chunks_its_candidates_by_its_own_sizes_and_not_by_those_of_main_text(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text("[recall.main-text]\nchunk_size = 3\n\n[curate]\nchunk_size = 1\n")
    steps = read_settings(None, environment(tmp_path), FLOW).steps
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
        read_settings(None, environment(tmp_path), FLOW)
