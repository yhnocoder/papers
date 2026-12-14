import pytest

from axv.papers.cache import Cache, Copy
from axv.papers.target import Paper

NAMES = ["arxiv.html", "arxiv.pdf"]
PAPER = Paper("2606.01234")


@pytest.fixture
def cache(tmp_path):
    return Cache(tmp_path)


def found(cache, paper, names=NAMES):
    return [(copy.paper.name, copy.name, copy.path.read_bytes()) for copy in cache.copies(paper, names)]


def test_a_copy_is_kept_under_the_paper_and_its_version(cache, tmp_path):
    kept = cache.keep(PAPER, 2, "arxiv.html", b"page")
    assert kept == Copy(PAPER.at_version(2), "arxiv.html", tmp_path / "2606.01234v2" / "arxiv.html")
    assert kept.path.read_bytes() == b"page"


def test_a_request_that_names_a_version_is_answered_with_that_version_only(cache):
    cache.keep(PAPER, 1, "arxiv.html", b"v1")
    cache.keep(PAPER, 3, "arxiv.html", b"v3")
    assert found(cache, PAPER.at_version(1)) == [("2606.01234v1", "arxiv.html", b"v1")]
    assert found(cache, PAPER.at_version(2)) == []


def test_a_request_without_a_version_is_answered_with_the_largest_version_kept_whenever_it_was_kept(cache):
    cache.keep(PAPER, 10, "arxiv.html", b"v10")
    cache.keep(PAPER, 9, "arxiv.html", b"v9")
    cache.keep(PAPER, 2, "arxiv.pdf", b"v2")
    assert found(cache, PAPER) == [("2606.01234v10", "arxiv.html", b"v10")]


def test_a_copy_is_kept_under_the_version_it_was_found_to_be_whatever_version_was_asked_for(cache):
    assert cache.keep(PAPER, 2, "arxiv.pdf", b"v2").paper == PAPER.at_version(2)
    assert found(cache, PAPER) == [("2606.01234v2", "arxiv.pdf", b"v2")]
    assert found(cache, PAPER.at_version(2)) == [("2606.01234v2", "arxiv.pdf", b"v2")]


def test_a_folder_without_a_version_is_no_copy_of_the_paper(cache, tmp_path):
    (tmp_path / "2606.01234").mkdir()
    (tmp_path / "2606.01234" / "arxiv.html").write_bytes(b"of no known version")
    assert found(cache, PAPER) == []


def test_the_largest_version_answers_even_when_it_lacks_the_file_asked_for(cache):
    cache.keep(PAPER, 2, "arxiv.html", b"v2")
    cache.keep(PAPER, 3, "arxiv.pdf", b"v3")
    assert found(cache, PAPER, ["arxiv.html"]) == []


def test_copies_come_in_the_order_they_were_asked_for(cache):
    cache.keep(PAPER, 1, "arxiv.pdf", b"pdf")
    cache.keep(PAPER, 1, "arxiv.html", b"page")
    assert [name for _paper, name, _content in found(cache, PAPER, ["arxiv.html", "other.html", "arxiv.pdf"])] == ["arxiv.html", "arxiv.pdf"]
    assert [name for _paper, name, _content in found(cache, PAPER, ["arxiv.pdf", "arxiv.html"])] == ["arxiv.pdf", "arxiv.html"]


def test_other_papers_and_folders_that_name_no_version_are_not_mistaken_for_versions(cache, tmp_path):
    cache.keep(Paper("2606.012345"), 7, "arxiv.html", b"a paper with a longer identifier")
    cache.keep(Paper("2606.0123"), 8, "arxiv.html", b"a paper with a shorter identifier")
    for name in ("2606.01234vx", "2606.01234v0", "2606.01234v2.bak", "2606.01234v"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "arxiv.html").write_bytes(b"not a version")
    (tmp_path / "2606.01234v5").write_bytes(b"a file, not a folder")
    assert found(cache, PAPER) == []
    cache.keep(PAPER, 1, "arxiv.html", b"v1")
    assert found(cache, PAPER) == [("2606.01234v1", "arxiv.html", b"v1")]


def test_keeping_again_replaces_the_copy_and_leaves_nothing_else_behind(cache):
    cache.keep(PAPER, 1, "arxiv.html", b"old")
    kept = cache.keep(PAPER, 1, "arxiv.html", b"new")
    assert kept.path.read_bytes() == b"new"
    assert [path.name for path in kept.path.parent.iterdir()] == ["arxiv.html"]


def test_a_copy_that_could_not_be_written_leaves_the_one_before_it(cache):
    kept = cache.keep(PAPER, 1, "arxiv.html", b"complete")
    with pytest.raises(TypeError):
        cache.keep(PAPER, 1, "arxiv.html", "not bytes")
    assert kept.path.read_bytes() == b"complete"
    assert [path.name for path in kept.path.parent.iterdir()] == ["arxiv.html"]


def test_nothing_is_found_before_anything_was_kept(tmp_path):
    assert Cache(tmp_path / "never-made").copies(PAPER, NAMES) == []
    assert not (tmp_path / "never-made").exists()
