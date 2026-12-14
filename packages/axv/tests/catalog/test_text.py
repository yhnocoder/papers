import pytest

from axv.catalog.text import one_line, optional_line, paragraphs


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("A Title", "A Title"),
        ("Cross sections at Tevatron and\n  LHC energies", "Cross sections at Tevatron and LHC energies"),
        ("  Ada  Lovelace ,\tAlan Turing \n", "Ada Lovelace , Alan Turing"),
        ("", ""),
        (None, ""),
    ],
)
def test_one_line_joins_everything_with_single_spaces(raw, clean):
    assert one_line(raw) == clean


@pytest.mark.parametrize(("raw", "clean"), [("12 pages", "12 pages"), (" 12  pages ", "12 pages"), ("  ", None), ("", None), (None, None)])
def test_optional_line_is_absent_when_nothing_is_left(raw, clean):
    assert optional_line(raw) == clean


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("One sentence. Another one.", "One sentence. Another one."),
        ("First paragraph.\n  Second paragraph.", "First paragraph.\nSecond paragraph."),
        ("  A calculation is\npresented for the\nproduction of pairs.\n", "A calculation is presented for the production of pairs."),
        ("  Wrapped first\nparagraph.\n  Wrapped second\nparagraph.\n", "Wrapped first paragraph.\nWrapped second paragraph."),
        ("First.\n\nSecond.\n \n\n  Third.  \n  ", "First.\nSecond.\nThird."),
        ("Two  spaces\tand a tab.", "Two spaces and a tab."),
        (None, ""),
    ],
)
def test_paragraphs_keeps_breaks_that_start_an_indented_line(raw, clean):
    assert paragraphs(raw) == clean
