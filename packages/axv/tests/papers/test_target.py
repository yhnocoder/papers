import re

import pytest

from axv.papers.target import Paper, TargetError, parse_target


@pytest.mark.parametrize(
    ("text", "paper"),
    [
        ("2606.01234", Paper("2606.01234")),
        ("2606.01234v2", Paper("2606.01234", 2)),
        ("0704.0001", Paper("0704.0001")),
        ("https://arxiv.org/abs/2606.01234", Paper("2606.01234")),
        ("https://arxiv.org/abs/2606.01234v3", Paper("2606.01234", 3)),
        ("http://www.arxiv.org/abs/2606.01234/", Paper("2606.01234")),
        ("https://arxiv.org/pdf/2606.01234", Paper("2606.01234")),
        ("https://arxiv.org/pdf/2606.01234v2.pdf", Paper("2606.01234", 2)),
        ("https://arxiv.org/html/2606.01234v1", Paper("2606.01234", 1)),
        ("https://arxiv.org/html/2606.01234v1/", Paper("2606.01234", 1)),
        ("https://arxiv.org/abs/2606.01234?context=cs#section", Paper("2606.01234")),
        ("https://ar5iv.labs.arxiv.org/html/2606.01234", Paper("2606.01234")),
        ("https://ar5iv.org/abs/2606.01234", Paper("2606.01234")),
    ],
)
def test_an_identifier_and_every_address_of_a_paper_name_the_same_paper(text, paper):
    assert parse_target(text) == paper


@pytest.mark.parametrize("text", ["hep-th/9901001", "math.GT/0309136v2", "https://arxiv.org/abs/hep-th/9901001"])
def test_an_identifier_of_the_old_style_is_refused_as_such(text):
    with pytest.raises(TargetError, match=r"is an identifier of the old style, which axv does not support$"):
        parse_target(text)


@pytest.mark.parametrize(
    ("text", "complaint"),
    [
        ("2606.123", "is not an arXiv identifier or an arXiv address"),
        ("2606.123456", "is not an arXiv identifier or an arXiv address"),
        ("2606.01234v0", "is not an arXiv identifier or an arXiv address"),
        ("2606.01234v", "is not an arXiv identifier or an arXiv address"),
        ("arXiv:2606.01234", "is not an arXiv identifier or an arXiv address"),
        ("paper.html", "is not an arXiv identifier or an arXiv address"),
        ("ftp://arxiv.org/abs/2606.01234", "is not an arXiv identifier or an arXiv address"),
        ("2613.01234", "names a month that does not exist"),
        ("2600.01234", "names a month that does not exist"),
        ("https://example.org/abs/2606.01234", "is not an address on arxiv.org or ar5iv"),
        ("https://arxiv.org.example.org/abs/2606.01234", "is not an address on arxiv.org or ar5iv"),
        ("https://arxiv.org/list/cs.CL/new", "is not the abs, pdf or html page of a paper"),
        ("https://arxiv.org/abs/", "is not the abs, pdf or html page of a paper"),
        ("https://arxiv.org/html/2606.01234v1/x1.png", "holds no arXiv identifier"),
        ("https://arxiv.org/abs/attention", "holds no arXiv identifier"),
    ],
)
def test_anything_else_is_refused_with_what_is_wrong_with_it(text, complaint):
    with pytest.raises(TargetError, match=f"^{re.escape(text)} {complaint}$"):
        parse_target(text)


def test_what_is_wrong_inside_an_address_is_said_of_the_identifier_in_it():
    with pytest.raises(TargetError, match=r"^2613\.01234 names a month that does not exist$"):
        parse_target("https://arxiv.org/abs/2613.01234")


def test_a_paper_is_named_with_its_version_when_one_was_asked_for():
    assert (Paper("2606.01234").name, Paper("2606.01234", 2).name) == ("2606.01234", "2606.01234v2")
    assert Paper("2606.01234").at_version(3) == Paper("2606.01234", 3)
    assert Paper("2606.01234", 2).at_version(None) == Paper("2606.01234")


def test_the_month_of_a_paper_is_read_from_its_identifier():
    assert (Paper("2606.01234").month, Paper("0704.0001").month) == ((2026, 6), (2007, 4))
