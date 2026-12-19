import resource
from contextlib import contextmanager

import pytest

from axv.papers.cache import Cache, Copy
from axv.papers.target import Versioned

NAMES = ["arxiv.html", "arxiv.pdf"]
FIRST = Versioned("2606.01234", 1)
SECOND = Versioned("2606.01234", 2)


@pytest.fixture
def cache(tmp_path):
    return Cache(tmp_path)


def found(cache, paper, names=NAMES):
    return [(copy.paper.name, copy.name, copy.path.read_bytes()) for copy in cache.copies(paper, names)]


def test_a_copy_is_kept_under_the_paper_and_its_version(cache, tmp_path):
    kept = cache.keep(SECOND, "arxiv.html", b"page")
    assert kept == Copy(SECOND, "arxiv.html", tmp_path / "2606.01234v2" / "arxiv.html")
    assert kept.path.read_bytes() == b"page"


def test_a_request_is_answered_with_the_version_it_names_only(cache):
    cache.keep(FIRST, "arxiv.html", b"v1")
    cache.keep(Versioned("2606.01234", 3), "arxiv.html", b"v3")
    assert found(cache, FIRST) == [("2606.01234v1", "arxiv.html", b"v1")]
    assert found(cache, SECOND) == []


def test_a_folder_without_a_version_is_no_copy_of_any_version(cache, tmp_path):
    (tmp_path / "2606.01234").mkdir()
    (tmp_path / "2606.01234" / "arxiv.html").write_bytes(b"of no known version")
    assert found(cache, FIRST) == []


def test_copies_come_in_the_order_they_were_asked_for(cache):
    cache.keep(FIRST, "arxiv.pdf", b"pdf")
    cache.keep(FIRST, "arxiv.html", b"page")
    assert [name for _paper, name, _content in found(cache, FIRST, ["arxiv.html", "other.html", "arxiv.pdf"])] == ["arxiv.html", "arxiv.pdf"]
    assert [name for _paper, name, _content in found(cache, FIRST, ["arxiv.pdf", "arxiv.html"])] == ["arxiv.pdf", "arxiv.html"]


def test_keeping_again_replaces_the_copy_and_leaves_nothing_else_behind(cache):
    cache.keep(FIRST, "arxiv.html", b"old")
    kept = cache.keep(FIRST, "arxiv.html", b"new")
    assert kept.path.read_bytes() == b"new"
    assert [path.name for path in kept.path.parent.iterdir()] == ["arxiv.html"]


@contextmanager
def files_cut_off_at(size):
    soft, hard = resource.getrlimit(resource.RLIMIT_FSIZE)
    resource.setrlimit(resource.RLIMIT_FSIZE, (size, hard))
    try:
        yield
    finally:
        resource.setrlimit(resource.RLIMIT_FSIZE, (soft, hard))


def test_a_copy_that_breaks_off_while_it_is_written_leaves_the_one_before_it(cache):
    kept = cache.keep(FIRST, "arxiv.html", b"complete")
    with files_cut_off_at(1024), pytest.raises(OSError, match="File too large"):
        cache.keep(FIRST, "arxiv.html", b"later" * 1024)
    assert kept.path.read_bytes() == b"complete"
    assert [path.name for path in kept.path.parent.iterdir()] == ["arxiv.html"]


def test_nothing_is_found_before_anything_was_kept(tmp_path):
    assert Cache(tmp_path / "never-made").copies(FIRST, NAMES) == []
    assert not (tmp_path / "never-made").exists()
