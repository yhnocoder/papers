import re
import tomllib
from datetime import date
from pathlib import Path

import pytest
from support.configs import in_repo, placed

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


def test_the_named_file_wins_over_everything_else(tmp_path):
    named = placed(tmp_path, "elsewhere", "mine.toml")
    placed(tmp_path, "from-variable.toml")
    placed(tmp_path, "repo", "packages", "axv", "axv.toml")
    assert find_config(named, in_repo(tmp_path, {"AXV_CONFIG": str(tmp_path / "from-variable.toml")})) == named


def test_a_named_file_may_be_relative_to_the_working_directory(tmp_path):
    named = placed(tmp_path, "repo", "packages", "axv", "local.toml")
    assert find_config(named.relative_to(named.parent), in_repo(tmp_path)) == named


def test_the_variable_wins_over_files_that_are_found(tmp_path):
    from_variable = placed(tmp_path, "from-variable.toml")
    placed(tmp_path, "repo", "axv.toml")
    assert find_config(None, in_repo(tmp_path, {"AXV_CONFIG": str(from_variable)})) == from_variable


@pytest.mark.parametrize("named", [True, False])
def test_a_file_asked_for_by_name_must_exist(tmp_path, named):
    missing = tmp_path / "missing.toml"
    placed(tmp_path, "repo", "axv.toml")
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        find_config(missing if named else None, in_repo(tmp_path, {} if named else {"AXV_CONFIG": str(missing)}))


def test_the_nearest_file_at_or_above_the_working_directory_is_used(tmp_path):
    placed(tmp_path, "axv.toml")
    nearer = placed(tmp_path, "repo", "axv.toml")
    placed(tmp_path, "home", ".config", "axv.toml")
    assert find_config(None, in_repo(tmp_path)) == nearer
    nearest = placed(tmp_path, "repo", "packages", "axv", "axv.toml")
    assert find_config(None, in_repo(tmp_path)) == nearest


def test_the_file_under_the_home_folder_is_the_last_resort(tmp_path):
    fallback = placed(tmp_path, "home", ".config", "axv.toml")
    assert find_config(None, in_repo(tmp_path)) == fallback


def test_finding_nothing_says_where_it_looked(tmp_path):
    with pytest.raises(
        ConfigError, match=r"no axv.toml in .*packages/axv or any folder above it, nor at .*home/.config/axv.toml; pass --config or set AXV_CONFIG"
    ):
        find_config(None, in_repo(tmp_path))


def test_the_folder_named_on_the_command_line_wins(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "data/kept"\n')
    assert folder_of(SHARED, Path("here"), None, in_repo(tmp_path)) == tmp_path / "repo" / "packages" / "axv" / "here"


def test_the_configured_folder_is_relative_to_the_config_file(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "data/kept"\n')
    assert folder_of(SHARED, None, None, in_repo(tmp_path)) == tmp_path / "repo" / "data" / "kept"


def test_the_configured_folder_may_be_absolute(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[{SHARED}]\ndir = "{tmp_path / "elsewhere"}"\n')
    assert folder_of(SHARED, None, None, in_repo(tmp_path)) == tmp_path / "elsewhere"


@pytest.mark.parametrize("config", [None, "", f"[{SHARED}]\ncategories = []\n", "[other]\ndir = 'x'\n"])
def test_without_a_configured_folder_the_cache_is_used(tmp_path, config):
    if config is not None:
        placed(tmp_path, "repo", "axv.toml").write_text(config)
    assert folder_of(SHARED, None, None, in_repo(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / FOLDERS[SHARED][1]


@of_each_part
def test_each_part_takes_the_folder_named_the_config_named_and_the_cache_of_the_environment(tmp_path, part):
    named_config = placed(tmp_path, "elsewhere", "chosen.toml")
    named_config.write_text(f'[{part}]\ndir = "kept"\n')
    assert folder_of(part, Path("here"), named_config, in_repo(tmp_path)) == tmp_path / "repo" / "packages" / "axv" / "here"
    assert folder_of(part, None, named_config, in_repo(tmp_path)) == tmp_path / "elsewhere" / "kept"
    assert folder_of(part, None, None, in_repo(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / FOLDERS[part][1]


def test_a_folder_configured_for_one_part_is_not_used_for_the_other(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text('[catalog]\ndir = "data/catalog"\n')
    assert cache_folder(None, None, in_repo(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / "papers"
    assert local_directory(None, None, in_repo(tmp_path)) == tmp_path / "repo" / "data" / "catalog"


@pytest.mark.parametrize("value", ["3", '""', '"  "', '["a"]'])
def test_a_configured_folder_that_is_not_a_path_is_refused(tmp_path, value):
    placed(tmp_path, "repo", "axv.toml").write_text(f"[{SHARED}]\ndir = {value}\n")
    with pytest.raises(ConfigError, match=re.escape(f"axv.toml: [{SHARED}] dir must be a folder path")):
        folder_of(SHARED, None, None, in_repo(tmp_path))


def test_a_config_named_for_its_folder_must_exist(tmp_path):
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        folder_of(SHARED, None, tmp_path / "missing.toml", in_repo(tmp_path))


def test_the_example_is_read_as_a_config():
    assert read_scope(EXAMPLE) == Scope(read_scope(SHIPPED).categories, date(2026, 1, 1))
    assert read_bucket(EXAMPLE) == "dailypapers-catalog"


@of_each_part
def test_the_example_names_the_folder_that_is_used_when_none_is_configured(tmp_path, part):
    at_home = in_repo(tmp_path)
    assert folder_of(part, None, EXAMPLE, at_home) == folder_of(part, None, None, at_home)


def test_the_example_names_the_recall_settings_that_are_used_when_none_are_configured(tmp_path):
    at_home = in_repo(tmp_path)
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
