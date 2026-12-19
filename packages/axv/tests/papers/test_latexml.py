import re

from support.served import FOLDER

from axv.papers import latexml

WITH_APPENDIX = FOLDER / "2606.06514v1"
WITHOUT_APPENDIX = FOLDER / "2606.06038v1"


def converted(folder, base=None):
    address = f"https://arxiv.org/html/{folder.name}" if base is None else base
    return latexml.to_markdown((folder / "arxiv.html").read_text(encoding="utf-8"), address)


def test_a_served_page_becomes_the_three_parts_arxiv2any_made_of_it():
    parts = converted(WITH_APPENDIX).parts
    assert parts["body"] == (WITH_APPENDIX / "paper.md").read_text(encoding="utf-8")
    assert parts["appendix"] == (WITH_APPENDIX / "appendix.md").read_text(encoding="utf-8")
    assert parts["references"] == (WITH_APPENDIX / "references.md").read_text(encoding="utf-8")


def test_tables_figures_and_the_errors_latexml_left_are_counted():
    assert converted(WITH_APPENDIX).counts == {"tables": 1, "figures": 7, "conversion_errors": 0}
    assert converted(WITHOUT_APPENDIX).counts == {"tables": 4, "figures": 1, "conversion_errors": 4}


def test_pictures_are_addressed_where_arxiv_serves_them():
    pictures = re.findall(r"!\[figure\]\(([^)]*)\)", converted(WITH_APPENDIX).parts["body"])
    assert pictures[:2] == ["https://arxiv.org/html/2606.06514v1/Frame-1.png", "https://arxiv.org/html/2606.06514v1/Frame-2.png"]
    assert all(picture.startswith("https://arxiv.org/html/2606.06514v1/") for picture in pictures)


def test_a_page_read_from_a_file_keeps_the_addresses_of_its_pictures_as_written():
    pictures = re.findall(r"!\[figure\]\(([^)]*)\)", converted(WITH_APPENDIX, base="").parts["body"])
    assert pictures[:2] == ["2606.06514v1/Frame-1.png", "2606.06514v1/Frame-2.png"]
