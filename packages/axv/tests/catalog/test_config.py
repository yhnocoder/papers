import re
from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from axv.catalog.config import Scope, read_bucket, read_scope
from axv.common.config import ConfigError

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
    path = written(tmp_path, '[catalog]\ncategories = ["cs.LG", "cs.CL"]\nstart = 2026-01-01\n\n[catalog.remote]\nbucket = "b"\n')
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


def test_a_config_file_that_is_not_text_is_refused_like_any_other_broken_one(tmp_path):
    path = written(tmp_path, "")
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
