import json
from datetime import date, timedelta
from functools import cache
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


@cache
def batch_days() -> dict[str, list[date]]:
    files = Store(FIXTURES / "announced").data_files()
    found: dict[str, list[date]] = {}
    days = (date(2026, 8, 24) + timedelta(days=offset) for offset in range(120))
    for day in (day for day in days if day.weekday() < 5):
        for paper in batch_papers(files, day).papers:
            found.setdefault(paper["id"], []).append(day)
    return found


def test_a_paper_held_back_and_announced_months_later_is_in_the_batch_whose_announcement_carried_it():
    assert batch_days()["2612.17348"] == [date(2026, 12, 11)]
    assert batch_days()["2612.22964"] == [date(2026, 12, 15)]


def test_a_paper_announced_a_day_later_than_its_submission_time_implies_is_in_the_batch_of_its_announcement():
    assert batch_days()["2612.23065"] == [date(2026, 12, 15)]


def test_a_paper_from_kaggle_is_in_the_batch_of_its_submission_time_since_kaggle_dates_a_paper_by_its_last_change():
    assert batch_days()["2612.15625"] == [date(2026, 12, 9)]


def test_a_paper_the_catalog_first_holds_at_its_second_version_is_in_the_batch_of_the_day_it_was_first_seen():
    assert batch_days()["2612.25536"] == [date(2026, 12, 17)]
