import re

import pytest
from support.served import BROKEN_OFF_PAGE, BROKEN_OFF_PDF, HTML, NO_PAGE, PAGE, PDF, PDFS, WATERMARK, Arxiv

from axv.papers.cache import Cache
from axv.papers.library import AbsentError, Library, RefusedError, TroubleError
from axv.papers.sources import ARXIV, SOURCES
from axv.papers.sources import PDF as PDF_SOURCE
from axv.papers.target import Paper

WITH_PAGE = Paper("2606.06038")
WITHOUT_PAGE = Paper("2606.02755")
NOWHERE = Paper("2606.09999")
BROKEN_OFF = Paper("2612.17333")


def library(tmp_path, arxiv, sources=SOURCES):
    return Library(Cache(tmp_path), arxiv.get, sources)


def kept_files(tmp_path):
    return sorted(path.relative_to(tmp_path).as_posix() for path in tmp_path.rglob("*") if path.is_file())


def test_a_page_asked_for_with_its_version_is_kept_as_served(tmp_path):
    arxiv = Arxiv()
    got = library(tmp_path, arxiv).obtain(WITH_PAGE.at_version(1), refresh=False)
    assert (got.copy.paper, got.source, got.cached) == (WITH_PAGE.at_version(1), ARXIV, False)
    assert got.copy.path == tmp_path / "2606.06038v1" / "arxiv.html"
    assert got.copy.path.read_bytes() == PAGE
    assert arxiv.requests == [HTML + "2606.06038v1"]


def test_a_paper_asked_for_without_a_version_is_kept_under_the_version_its_page_states(tmp_path):
    arxiv = Arxiv()
    got = library(tmp_path, arxiv).obtain(WITH_PAGE, refresh=False)
    assert (got.copy.paper, kept_files(tmp_path)) == (WITH_PAGE.at_version(1), ["2606.06038v1/arxiv.html"])
    assert arxiv.requests == [HTML + "2606.06038"]


def test_a_paper_without_a_page_is_obtained_as_its_pdf_under_the_version_in_the_headers(tmp_path):
    arxiv = Arxiv()
    got = library(tmp_path, arxiv).obtain(WITHOUT_PAGE, refresh=False)
    assert (got.copy.paper, got.source, got.cached) == (WITHOUT_PAGE.at_version(1), PDF_SOURCE, False)
    assert got.copy.path == tmp_path / "2606.02755v1" / "arxiv.pdf"
    assert got.copy.path.read_bytes() == PDF
    assert arxiv.requests == [HTML + "2606.02755", PDFS + "2606.02755"]


def test_a_page_that_breaks_off_is_kept_but_the_pdf_of_the_version_it_states_is_obtained(tmp_path):
    arxiv = Arxiv()
    got = library(tmp_path, arxiv).obtain(BROKEN_OFF, refresh=False)
    assert (got.copy.paper, got.source, got.cached) == (BROKEN_OFF.at_version(1), PDF_SOURCE, False)
    assert got.copy.path.read_bytes() == BROKEN_OFF_PDF
    assert arxiv.requests == [HTML + "2612.17333", PDFS + "2612.17333v1"]
    assert kept_files(tmp_path) == ["2612.17333v1/arxiv.html", "2612.17333v1/arxiv.pdf"]


def test_a_page_in_the_cache_that_breaks_off_is_not_requested_again_and_the_pdf_is_obtained_once(tmp_path):
    (tmp_path / "2612.17333v1").mkdir()
    (tmp_path / "2612.17333v1" / "arxiv.html").write_bytes(BROKEN_OFF_PAGE)
    arxiv = Arxiv()
    got = library(tmp_path, arxiv).obtain(BROKEN_OFF, refresh=False)
    again = library(tmp_path, arxiv).obtain(BROKEN_OFF, refresh=False)
    assert [(each.source, each.cached) for each in (got, again)] == [(PDF_SOURCE, False), (PDF_SOURCE, True)]
    assert arxiv.requests == [PDFS + "2612.17333v1"]


def test_a_page_that_breaks_off_is_absent_when_the_pdf_may_not_be_used(tmp_path):
    told = "arXiv does not offer 2612.17333v1: its html breaks off before the end: it cites works but holds no bibliography"
    with pytest.raises(AbsentError, match=f"^{re.escape(told)}$"):
        library(tmp_path, Arxiv(), [ARXIV]).obtain(BROKEN_OFF, refresh=False)


def test_what_the_cache_holds_is_not_requested_again(tmp_path):
    library(tmp_path, Arxiv()).obtain(WITH_PAGE, refresh=False)
    library(tmp_path, Arxiv()).obtain(WITHOUT_PAGE.at_version(1), refresh=False)
    arxiv = Arxiv()
    again = [library(tmp_path, arxiv).obtain(paper, refresh=False) for paper in (WITH_PAGE, WITH_PAGE.at_version(1), WITHOUT_PAGE)]
    assert [(got.copy.paper.name, got.source.name, got.cached) for got in again] == [
        ("2606.06038v1", "arxiv", True),
        ("2606.06038v1", "arxiv", True),
        ("2606.02755v1", "pdf", True),
    ]
    assert arxiv.requests == []


def test_another_version_than_the_one_kept_is_requested(tmp_path):
    library(tmp_path, Arxiv()).obtain(WITH_PAGE.at_version(1), refresh=False)
    second = PAGE.replace(WATERMARK, b"arXiv:2606.06038v2 [cs.CL] 20 Jun 2026")
    arxiv = Arxiv(**{HTML + "2606.06038v2": (200, second, "")})
    got = library(tmp_path, arxiv).obtain(WITH_PAGE.at_version(2), refresh=False)
    assert (got.copy.paper, got.cached, arxiv.requests) == (WITH_PAGE.at_version(2), False, [HTML + "2606.06038v2"])
    assert kept_files(tmp_path) == ["2606.06038v1/arxiv.html", "2606.06038v2/arxiv.html"]


def test_refreshing_requests_again_and_keeps_the_newer_version_beside_the_older(tmp_path):
    library(tmp_path, Arxiv()).obtain(WITH_PAGE, refresh=False)
    second = PAGE.replace(WATERMARK, b"arXiv:2606.06038v2 [cs.CL] 20 Jun 2026")
    arxiv = Arxiv(**{HTML + "2606.06038": (200, second, "")})
    got = library(tmp_path, arxiv).obtain(WITH_PAGE, refresh=True)
    assert (got.copy.paper, got.cached, arxiv.requests) == (WITH_PAGE.at_version(2), False, [HTML + "2606.06038"])
    assert library(tmp_path, Arxiv()).obtain(WITH_PAGE, refresh=False).copy.path.read_bytes() == second


def test_only_the_sources_allowed_are_asked_and_only_their_copies_are_used(tmp_path):
    library(tmp_path, Arxiv()).obtain(WITHOUT_PAGE, refresh=False)
    arxiv = Arxiv()
    with pytest.raises(AbsentError):
        library(tmp_path, arxiv, [ARXIV]).obtain(WITHOUT_PAGE, refresh=False)
    assert arxiv.requests == [HTML + "2606.02755"]
    served_both = Arxiv(**{PDFS + "2606.06038": (200, PDF, 'content-disposition: inline; filename="2606.06038v1.pdf"\n')})
    got = library(tmp_path, served_both, [PDF_SOURCE]).obtain(WITH_PAGE, refresh=False)
    assert (got.source, served_both.requests) == (PDF_SOURCE, [PDFS + "2606.06038"])


def test_a_paper_that_arxiv_has_in_no_form_is_absent_and_nothing_is_kept(tmp_path):
    arxiv = Arxiv()
    with pytest.raises(AbsentError, match=r"^arXiv does not offer 2606\.09999v3: it has no html of it and it has no pdf of it$"):
        library(tmp_path, arxiv).obtain(NOWHERE.at_version(3), refresh=False)
    assert arxiv.requests == [HTML + "2606.09999v3", PDFS + "2606.09999v3"]
    assert kept_files(tmp_path) == []


def test_a_page_that_states_no_version_is_passed_over_when_no_version_was_asked_for(tmp_path):
    arxiv = Arxiv(**{HTML + "2606.06038": (200, PAGE.replace(WATERMARK, b""), "")})
    with pytest.raises(AbsentError, match=r"its html does not state a version and it has no pdf of it$"):
        library(tmp_path, arxiv).obtain(WITH_PAGE, refresh=False)
    assert kept_files(tmp_path) == []


@pytest.mark.parametrize("status", [403, 429, 503])
def test_a_refusal_ends_the_attempt_without_asking_the_next_source(tmp_path, status):
    arxiv = Arxiv(**{HTML + "2606.02755": status})
    told = f"arXiv refused a request: export.arxiv.org answered {status} for https://export.arxiv.org/html/2606.02755; "
    with pytest.raises(RefusedError, match=f"^{re.escape(told)}more requests right after a refusal look like an attack to arXiv$"):
        library(tmp_path, arxiv).obtain(WITHOUT_PAGE, refresh=False)
    assert arxiv.requests == [HTML + "2606.02755"]


def test_a_refusal_tells_how_long_arxiv_asked_to_wait(tmp_path):
    _status, body, headers = NO_PAGE
    throttled = Arxiv(**{HTML + "2606.02755": (503, body, headers.replace("retry-after: 0", "retry-after: 60"))})
    with pytest.raises(RefusedError, match=r"answered 503 for https://export\.arxiv\.org/html/2606\.02755, asking to wait 60 seconds;"):
        library(tmp_path, throttled).obtain(WITHOUT_PAGE, refresh=False)


def test_a_missing_page_that_says_to_retry_after_no_time_is_not_a_refusal(tmp_path):
    status, _body, headers = NO_PAGE
    assert (status, "retry-after: 0" in headers) == (404, True)
    got = library(tmp_path, Arxiv()).obtain(WITHOUT_PAGE, refresh=False)
    assert got.source.name == "pdf"


@pytest.mark.parametrize("answer", [500, 502, 301, 400, "unreachable"])
def test_no_answer_about_the_paper_is_a_trouble_and_the_next_source_is_not_asked(tmp_path, answer):
    arxiv = Arxiv().serving(HTML + "2606.02755", answer)
    with pytest.raises(
        TroubleError, match=r"^export\.arxiv\.org (answered \d+ for https://export\.arxiv\.org/html/2606\.02755|could not be reached: timed out)$"
    ):
        library(tmp_path, arxiv).obtain(WITHOUT_PAGE, refresh=False)
    assert arxiv.requests == [HTML + "2606.02755"]
    assert kept_files(tmp_path) == []


def test_a_trouble_with_the_pdf_after_a_missing_page_keeps_nothing(tmp_path):
    arxiv = Arxiv(**{PDFS + "2606.02755": 500})
    with pytest.raises(TroubleError):
        library(tmp_path, arxiv).obtain(WITHOUT_PAGE, refresh=False)
    assert kept_files(tmp_path) == []
