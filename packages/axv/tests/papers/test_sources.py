from email import message_from_string
from pathlib import Path

import pytest

from axv.common.web import Reply
from axv.papers.sources import ARXIV, PDF, SOURCES
from axv.papers.target import Paper

SERVED = Path(__file__).parent.parent / "fixtures" / "papers"
PAGE = (SERVED / "2606.06038v1" / "arxiv.html").read_bytes()
PDF_HEADERS = (SERVED / "2606.02755" / "pdf.headers").read_text()
WITH_PAGE = Paper("2606.06038")
WITHOUT_PAGE = Paper("2606.02755")
WATERMARK = b"arXiv:2606.06038v1 [cs.CL] 04 Jun 2026"


def page(body=PAGE):
    return Reply(ARXIV.url(WITH_PAGE), 200, body)


def pdf(headers=PDF_HEADERS):
    return Reply(PDF.url(WITHOUT_PAGE), 200, b"%PDF-1.4", message_from_string(headers))


def test_the_page_is_asked_for_before_the_pdf_and_each_is_kept_under_its_own_name():
    assert [(source.name, source.file) for source in SOURCES] == [("arxiv", "arxiv.html"), ("pdf", "arxiv.pdf")]


def test_a_paper_is_asked_for_at_the_address_export_serves_it_at_with_its_version_when_one_was_named():
    assert ARXIV.url(WITH_PAGE.at_version(1)) == "https://export.arxiv.org/html/2606.06038v1"
    assert ARXIV.url(WITH_PAGE) == "https://export.arxiv.org/html/2606.06038"
    assert PDF.url(WITHOUT_PAGE) == "https://export.arxiv.org/pdf/2606.02755"
    assert PDF.url(WITHOUT_PAGE.at_version(1)) == "https://export.arxiv.org/pdf/2606.02755v1"


def test_a_paper_is_named_by_the_address_on_arxiv_org_that_export_points_to_as_canonical():
    assert "link: <https://arxiv.org/pdf/2606.02755>; rel='canonical'" in PDF_HEADERS
    assert PDF.canonical(WITHOUT_PAGE) == "https://arxiv.org/pdf/2606.02755"
    assert ARXIV.canonical(WITH_PAGE.at_version(1)) == "https://arxiv.org/html/2606.06038v1"


def test_the_version_of_a_served_page_is_read_from_its_watermark():
    assert PAGE.count(WATERMARK) == 1
    assert ARXIV.version_in(WITH_PAGE, page()) == 1


def test_the_version_of_a_served_pdf_is_read_from_the_file_name_in_its_headers():
    assert 'content-disposition: inline; filename="2606.02755v1.pdf"' in PDF_HEADERS
    assert PDF.version_in(WITHOUT_PAGE, pdf()) == 1


def test_a_version_of_several_digits_is_read_whole():
    assert ARXIV.version_in(WITH_PAGE, page(PAGE.replace(WATERMARK, b"arXiv:2606.06038v12 [cs.CL] 04 Jun 2026"))) == 12
    assert PDF.version_in(WITHOUT_PAGE, pdf(PDF_HEADERS.replace("2606.02755v1.pdf", "2606.02755v12.pdf"))) == 12


def test_a_later_mention_of_another_version_in_the_text_does_not_change_the_version_read():
    cited = PAGE.replace(b"</article>", b"<p>An earlier draft is arXiv:2606.06038v3.</p></article>", 1)
    assert cited != PAGE
    assert ARXIV.version_in(WITH_PAGE, page(cited)) == 1


@pytest.mark.parametrize(
    "body",
    [
        PAGE.replace(WATERMARK, b""),
        PAGE.replace(WATERMARK, b"arXiv:2606.06039v1 [cs.CL] 04 Jun 2026"),
        PAGE.replace(WATERMARK, b"arXiv:2606.06038 [cs.CL] 04 Jun 2026"),
        PAGE.replace(WATERMARK, b"arXiv:2606.06038v0 [cs.CL] 04 Jun 2026"),
        b"",
    ],
    ids=["no watermark", "another paper", "no version", "version zero", "empty"],
)
def test_a_page_that_does_not_state_a_version_of_this_paper_has_no_version(body):
    assert body != PAGE
    assert ARXIV.version_in(WITH_PAGE, page(body)) is None


@pytest.mark.parametrize(
    "headers",
    [
        PDF_HEADERS.replace('content-disposition: inline; filename="2606.02755v1.pdf"\n', ""),
        PDF_HEADERS.replace("2606.02755v1.pdf", "2606.02756v1.pdf"),
        PDF_HEADERS.replace("2606.02755v1.pdf", "2606.02755.pdf"),
        PDF_HEADERS.replace("2606.02755v1.pdf", "2606.02755v1.html"),
    ],
    ids=["no file name", "another paper", "no version", "not a pdf"],
)
def test_a_pdf_whose_headers_do_not_name_a_version_of_this_paper_has_no_version(headers):
    assert headers != PDF_HEADERS
    assert PDF.version_in(WITHOUT_PAGE, pdf(headers)) is None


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
