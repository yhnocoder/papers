import io
import re
from datetime import UTC, datetime

import pytest
from support.offline import no_get, no_pause

from axv.config import ConfigError
from axv.environment import Environment
from axv.papers.config import arxiv_site
from axv.sites import Site


def environment(tmp_path):
    return Environment({}, tmp_path / "repo", tmp_path / "home", lambda: datetime(2026, 12, 14, tzinfo=UTC), io.StringIO(), io.StringIO(), no_get, no_pause)


def configured(tmp_path, text):
    path = tmp_path / "repo" / "axv.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    return environment(tmp_path)


@pytest.mark.parametrize("text", [None, "", "[papers]\n", '[papers]\ndir = "kept"\n', "[catalog]\ninterval = 2\n"])
def test_requests_to_arxiv_are_fifteen_seconds_apart_unless_configured(tmp_path, text):
    at = environment(tmp_path) if text is None else configured(tmp_path, text)
    assert arxiv_site(None, at) == Site("arxiv.org", 15.0)


@pytest.mark.parametrize(("written", "interval"), [("5", 5.0), ("7.5", 7.5), ("0", 0.0), ("60", 60.0), ("600", 600.0)])
def test_the_configured_interval_is_used_as_written_even_below_what_arxiv_asks_for(tmp_path, written, interval):
    assert arxiv_site(None, configured(tmp_path, f"[papers]\ninterval = {written}\n")) == Site("arxiv.org", interval)


@pytest.mark.parametrize("written", ['"15"', "true", "-1", "inf", "nan", "600.5", "[15]"])
def test_an_interval_that_is_not_a_number_of_seconds_within_reach_is_refused(tmp_path, written):
    at = configured(tmp_path, f"[papers]\ninterval = {written}\n")
    with pytest.raises(ConfigError, match=re.escape("axv.toml: [papers] interval must be a number of seconds from 0 to 600")):
        arxiv_site(None, at)


def test_the_interval_is_read_from_the_config_that_was_named(tmp_path):
    configured(tmp_path, "[papers]\ninterval = 5\n")
    named = tmp_path / "other.toml"
    named.write_text("[papers]\ninterval = 30\n")
    assert arxiv_site(named, environment(tmp_path)) == Site("arxiv.org", 30.0)
    with pytest.raises(ConfigError, match=re.escape("missing.toml: no such config file")):
        arxiv_site(tmp_path / "missing.toml", environment(tmp_path))
