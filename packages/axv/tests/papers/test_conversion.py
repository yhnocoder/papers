import re

import pytest
from support.served import FOLDER, PAGE, PDF

from axv.papers import latexml, pdf
from axv.papers.rendering import ConversionError

WITH_APPENDIX = FOLDER / "2606.06514v1"
WITHOUT_APPENDIX = FOLDER / "2606.06038v1"
PDF_ONLY = FOLDER / "2606.02755"


def converted(folder, base=None):
    address = f"https://arxiv.org/html/{folder.name}" if base is None else base
    return latexml.to_markdown((folder / "arxiv.html").read_text(encoding="utf-8"), address)


@pytest.mark.parametrize("folder", [WITH_APPENDIX, WITHOUT_APPENDIX], ids=lambda folder: folder.name)
def test_a_served_page_becomes_the_three_parts_arxiv2any_made_of_it(folder):
    parts = converted(folder).parts
    assert parts["body"] == (folder / "paper.md").read_text(encoding="utf-8")
    assert parts["appendix"] == (folder / "appendix.md").read_text(encoding="utf-8")
    assert parts["references"] == (folder / "references.md").read_text(encoding="utf-8")


def test_tables_figures_and_the_errors_latexml_left_are_counted():
    assert converted(WITH_APPENDIX).counts == {"tables": 1, "figures": 7, "conversion_errors": 0}
    assert converted(WITHOUT_APPENDIX).counts == {"tables": 4, "figures": 1, "conversion_errors": 4}


def test_a_paper_without_an_appendix_has_an_empty_one():
    assert (converted(WITH_APPENDIX).parts["appendix"] != "", converted(WITHOUT_APPENDIX).parts["appendix"]) == (True, "")


def test_pictures_are_addressed_where_arxiv_serves_them():
    pictures = re.findall(r"!\[figure\]\(([^)]*)\)", converted(WITH_APPENDIX).parts["body"])
    assert pictures[:2] == ["https://arxiv.org/html/2606.06514v1/Frame-1.png", "https://arxiv.org/html/2606.06514v1/Frame-2.png"]
    assert all(picture.startswith("https://arxiv.org/html/2606.06514v1/") for picture in pictures)


def test_a_page_read_from_a_file_keeps_the_addresses_of_its_pictures_as_written():
    pictures = re.findall(r"!\[figure\]\(([^)]*)\)", converted(WITH_APPENDIX, base="").parts["body"])
    assert pictures[:2] == ["2606.06514v1/Frame-1.png", "2606.06514v1/Frame-2.png"]


def test_a_page_without_the_article_latexml_makes_cannot_be_converted():
    page = PAGE.decode().replace('class="ltx_document', 'class="other_document')
    assert page != PAGE.decode()
    with pytest.raises(ConversionError, match="the page holds no article made by LaTeXML"):
        latexml.to_markdown(page, "")


def test_a_served_pdf_becomes_the_plain_text_arxiv2any_made_of_it():
    made = pdf.to_text(PDF)
    assert made.parts == {"body": (PDF_ONLY / "paper.md").read_text(encoding="utf-8")}
    assert made.counts == {}


def test_a_pdf_that_broke_off_at_its_start_cannot_be_converted():
    with pytest.raises(ConversionError, match="the pdf cannot be read"):
        pdf.to_text(PDF[:20])


@pytest.mark.parametrize("kept", [2000, 40000])
def test_a_pdf_that_broke_off_later_holds_no_text_and_is_not_taken_for_an_empty_paper(kept):
    with pytest.raises(ConversionError, match="the pdf holds no text"):
        pdf.to_text(PDF[:kept])
