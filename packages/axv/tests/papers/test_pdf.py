import pytest
from support.served import FOLDER, PDF

from axv.papers import pdf
from axv.papers.rendering import ConversionError

PDF_ONLY = FOLDER / "2606.02755"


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
