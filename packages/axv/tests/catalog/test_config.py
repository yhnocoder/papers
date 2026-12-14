import io
import re
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from support.offline import no_fetch, no_pause

from axv.catalog.config import ConfigError, Scope, find_config, local_directory, read_bucket, read_scope
from axv.environment import Environment

SCOPE = Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))
INSIDE = datetime(2026, 6, 2, 17, 30, tzinfo=UTC)


@pytest.mark.parametrize("cats", [("cs.LG",), ("math.OC", "cs.CL"), ("cs.CL", "cs.LG", "stat.ML")])
def test_covers_a_paper_with_any_target_category(cats):
    assert SCOPE.covers(cats, INSIDE)


@pytest.mark.parametrize("cats", [(), ("cs.CV",), ("math.OC", "stat.ML")])
def test_leaves_out_a_paper_without_a_target_category(cats):
    assert not SCOPE.covers(cats, INSIDE)


def test_start_is_the_first_covered_day_in_utc():
    assert SCOPE.covers(("cs.LG",), datetime(2026, 1, 1, 0, 0, tzinfo=UTC))
    assert not SCOPE.covers(("cs.LG",), datetime(2025, 12, 31, 23, 59, 59, tzinfo=UTC))
    assert not SCOPE.covers(("cs.LG",), datetime(2026, 1, 1, 7, 0, tzinfo=timezone(timedelta(hours=8))))


def written(tmp_path, text):
    path = tmp_path / "axv.toml"
    path.write_text(text)
    return path


def test_reads_the_scope_from_the_catalog_section(tmp_path):
    path = written(tmp_path, '[catalog]\ncategories = ["cs.LG", "cs.CL"]\nstart = 2026-01-01\n\n[catalog.store]\nbucket = "b"\n')
    assert read_scope(path) == Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ("", "the [catalog] section is missing"),
        ("catalog = 3", "the [catalog] section is missing"),
        ("[catalog]\nstart = 2026-01-01", "categories must be a list with at least one category name"),
        ("[catalog]\ncategories = []\nstart = 2026-01-01", "categories must be a list with at least one category name"),
        ('[catalog]\ncategories = "cs.LG"\nstart = 2026-01-01', "categories must be a list with at least one category name"),
        ('[catalog]\ncategories = ["cs.LG"]', "start must be a date written without quotes"),
        ('[catalog]\ncategories = ["cs.LG"]\nstart = "2026-01-01"', "start must be a date written without quotes"),
        ('[catalog]\ncategories = ["cs.LG"]\nstart = 2026-01-01T00:00:00', "start must be a date written without quotes"),
        ("[catalog", "axv.toml: "),
    ],
)
def test_names_the_file_and_what_is_wrong_with_it(tmp_path, text, complaint):
    path = written(tmp_path, text)
    with pytest.raises(ConfigError) as raised:
        read_scope(path)
    assert str(raised.value).startswith(f"{path}: ")
    assert str(raised.value).count(str(path)) == 1
    assert complaint in str(raised.value)


def environment(tmp_path, variables=None):
    return Environment(
        variables or {},
        tmp_path / "repo" / "packages" / "axv",
        tmp_path / "home",
        lambda: datetime(2026, 12, 14, tzinfo=UTC),
        io.StringIO(),
        io.StringIO(),
        no_fetch,
        no_pause,
    )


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
    placed(tmp_path, "repo", "axv.toml").write_text('[catalog]\ndir = "data/catalog"\n')
    assert local_directory(Path("here"), None, environment(tmp_path)) == tmp_path / "repo" / "packages" / "axv" / "here"


def test_the_configured_folder_is_relative_to_the_config_file(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text('[catalog]\ndir = "data/catalog"\n')
    assert local_directory(None, None, environment(tmp_path)) == tmp_path / "repo" / "data" / "catalog"


def test_the_configured_folder_may_be_absolute(tmp_path):
    placed(tmp_path, "repo", "axv.toml").write_text(f'[catalog]\ndir = "{tmp_path / "elsewhere"}"\n')
    assert local_directory(None, None, environment(tmp_path)) == tmp_path / "elsewhere"


@pytest.mark.parametrize("config", [None, "", "[catalog]\ncategories = []\n", "[other]\ndir = 'x'\n"])
def test_without_a_configured_folder_the_cache_is_used(tmp_path, config):
    if config is not None:
        placed(tmp_path, "repo", "axv.toml").write_text(config)
    assert local_directory(None, None, environment(tmp_path)) == tmp_path / "home" / ".cache" / "axv" / "catalog" / "v2026-12-14"


@pytest.mark.parametrize("value", ["3", '""', '"  "', '["a"]'])
def test_a_configured_folder_that_is_not_a_path_is_refused(tmp_path, value):
    placed(tmp_path, "repo", "axv.toml").write_text(f"[catalog]\ndir = {value}\n")
    with pytest.raises(ConfigError, match=re.escape("axv.toml: [catalog] dir must be a folder path")):
        local_directory(None, None, environment(tmp_path))


def test_a_config_named_for_its_folder_must_exist(tmp_path):
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        local_directory(None, tmp_path / "missing.toml", environment(tmp_path))


def test_a_config_file_that_is_not_text_is_refused_like_any_other_broken_one(tmp_path):
    path = placed(tmp_path, "repo", "axv.toml")
    path.write_bytes(b"[catalog]\n# \xff\n")
    with pytest.raises(ConfigError, match=re.escape(str(path))):
        read_scope(path)


def test_reads_the_bucket_of_the_remote_catalog(tmp_path):
    assert read_bucket(written(tmp_path, '[catalog]\ncategories = ["cs.LG"]\nstart = 2026-01-01\n\n[catalog.remote]\nbucket = " papers "\n')) == "papers"


@pytest.mark.parametrize(
    "text", ["", "[catalog]\n", "[catalog]\nremote = 3\n", "[catalog.remote]\n", "[catalog.remote]\nbucket = 3\n", '[catalog.remote]\nbucket = " "\n']
)
def test_a_config_without_a_bucket_cannot_reach_the_remote_catalog(tmp_path, text):
    with pytest.raises(ConfigError, match=re.escape("[catalog.remote] bucket must name the bucket")):
        read_bucket(written(tmp_path, text))
