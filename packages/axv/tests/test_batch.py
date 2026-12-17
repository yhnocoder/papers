import json
from datetime import date
from pathlib import Path

import pytest

from axv.batch import BatchError, batch_papers, withdrawn
from axv.catalog.store import Store

FIXTURES = Path(__file__).parent / "fixtures" / "batch"


def test_a_paper_whose_authors_withdrew_it_is_left_out_of_the_batch():
    chosen = batch_papers(Store(FIXTURES / "catalog").data_files(), date(2026, 6, 4))
    assert [paper["title"] for paper in chosen.withdrawn] == ["Answer Presence Drives RAG Rewriting Gains"]


def test_a_withdrawal_is_told_from_the_comments_of_the_latest_version_as_arxiv_shows_it():
    rows = [json.loads(line) for line in (FIXTURES / "withdrawals.jsonl").read_text().splitlines()]
    assert {row["id"]: withdrawn(row) for row in rows} == {row["id"]: row["withdrawn_on_arxiv"] for row in rows}


def test_a_weekend_day_has_no_batch():
    with pytest.raises(BatchError, match="weekend"):
        batch_papers(Store(FIXTURES / "catalog").data_files(), date(2026, 6, 6))
