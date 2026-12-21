import gzip
import io
from datetime import UTC, datetime

from support.edits import files_in
from support.s3 import FakeS3
from support.served import HTML, PDFS, Arxiv

from axv.common.buckets import POOL_KEYS
from axv.common.storage import Bucket, storage_of
from axv.papers.cache import Cache
from axv.papers.library import Library
from axv.papers.shelf import Shelf
from axv.papers.sources import ARXIV, SOURCES
from axv.papers.sources import PDF as PDF_SOURCE
from axv.papers.target import Versioned

NOW = datetime(2026, 12, 19, 8, 0, tzinfo=UTC)
POOL = "dailypapers-pool"
WITH_PAGE = Versioned("2606.06038", 1)
WITHOUT_PAGE = Versioned("2606.02755", 1)
BROKEN_OFF = Versioned("2612.17333", 1)


def shelf_on(s3):
    return Shelf(Bucket(storage_of(POOL_KEYS, s3.variables(), lambda: NOW), POOL))


def obtained(folder, s3, arxiv, *papers):
    library = Library(Cache(folder), arxiv.get, SOURCES, shelf_on(s3))
    return [library.obtain(paper, refresh=False) for paper in papers]


def test_the_original_main_text_goes_to_the_bucket_once_and_another_machine_reads_it_from_there_instead_of_arxiv(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    papers = (WITH_PAGE, WITHOUT_PAGE, BROKEN_OFF)
    with FakeS3() as s3:
        arxiv = Arxiv()
        obtained(first, s3, arxiv, *papers)
        assert sorted(arxiv.requests) == sorted(
            [HTML + WITH_PAGE.name, HTML + WITHOUT_PAGE.name, PDFS + WITHOUT_PAGE.name, HTML + BROKEN_OFF.name, PDFS + BROKEN_OFF.name]
        )
        actions = shelf_on(s3).uploads(first, papers, io.StringIO())
        for action in actions:
            action.done()
        assert s3.keys(POOL) == [f"papers/{WITHOUT_PAGE.name}/arxiv.pdf", f"papers/{WITH_PAGE.name}/arxiv.html.gz", f"papers/{BROKEN_OFF.name}/arxiv.pdf"]
        assert gzip.decompress(s3.objects[POOL, f"papers/{WITH_PAGE.name}/arxiv.html.gz"]) == (first / WITH_PAGE.name / ARXIV.file).read_bytes()
        assert [request["headers"].get("if-none-match") for request in s3.requests if request["method"] == "PUT"] == ["*"] * 3
        before = len(s3.requests)
        assert shelf_on(s3).uploads(first, papers, io.StringIO()) == []
        assert [request["method"] for request in s3.requests[before:]] == ["HEAD"] * 3
        arxiv = Arxiv()
        got = obtained(second, s3, arxiv, *papers)
        assert arxiv.requests == []
        assert [each.source for each in got] == [ARXIV, PDF_SOURCE, PDF_SOURCE]
        assert files_in(second) == sorted(f"{paper.name}/{source.file}" for paper, source in zip(papers, (ARXIV, PDF_SOURCE, PDF_SOURCE), strict=True))
