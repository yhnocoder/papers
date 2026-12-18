from pathlib import Path

from axv.papers.sources import ARXIV, PDF, SOURCES
from axv.papers.target import Versioned

SERVED = Path(__file__).parent.parent / "fixtures" / "papers"
PAGE = (SERVED / "2606.06038v1" / "arxiv.html").read_bytes()
PDF_HEADERS = (SERVED / "2606.02755" / "pdf.headers").read_text()
WITH_PAGE = Versioned("2606.06038", 1)
WITHOUT_PAGE = Versioned("2606.02755", 1)


def test_the_page_is_asked_for_before_the_pdf_and_each_is_kept_under_its_own_name():
    assert [(source.name, source.file) for source in SOURCES] == [("arxiv", "arxiv.html"), ("pdf", "arxiv.pdf")]


def test_a_paper_is_asked_for_at_the_address_export_serves_its_version_at():
    assert ARXIV.url(WITH_PAGE) == "https://export.arxiv.org/html/2606.06038v1"
    assert PDF.url(WITHOUT_PAGE) == "https://export.arxiv.org/pdf/2606.02755v1"


def test_a_paper_is_named_by_the_address_on_arxiv_org_that_export_points_to_as_canonical():
    assert "link: <https://arxiv.org/pdf/2606.02755>; rel='canonical'" in PDF_HEADERS
    assert PDF.canonical(WITHOUT_PAGE) == "https://arxiv.org/pdf/2606.02755v1"
    assert ARXIV.canonical(WITH_PAGE) == "https://arxiv.org/html/2606.06038v1"


def test_a_page_that_latexml_broke_off_before_the_bibliography_falls_short_and_complete_pages_do_not():
    assert ARXIV.shortfall((SERVED / "2612.17333v1" / "arxiv.html").read_bytes()) == (
        "its html breaks off before the end: it cites works but holds no bibliography"
    )
    assert ARXIV.shortfall(PAGE) is None
    assert ARXIV.shortfall((SERVED / "2606.06514v1" / "arxiv.html").read_bytes()) is None


def test_a_page_whose_citations_found_no_entries_is_still_complete_when_latexml_reached_the_bibliography():
    broken_off = (SERVED / "2612.17333v1" / "arxiv.html").read_bytes()
    empty_bibliography = b'<section id="bib" class="ltx_bibliography" lang="en">\n<h2 class="ltx_title ltx_title_bibliography">References</h2>\n</section>\n'
    reached = broken_off.replace(b"</article>", empty_bibliography + b"</article>")
    assert ARXIV.shortfall(reached) is None


def test_a_page_that_cites_nothing_is_not_judged_by_its_bibliography():
    cited = (SERVED / "2612.17333v1" / "arxiv.html").read_bytes()
    assert ARXIV.shortfall(cited.replace(b"ltx_cite ", b"ltx_text ")) is None
