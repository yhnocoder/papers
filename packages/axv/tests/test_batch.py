from datetime import date, timedelta
from functools import cache
from pathlib import Path

import pytest
from support.edits import rows_in

from axv.batch import BatchError, CatalogBehindError, batch_papers, withdrawn
from axv.catalog.store import Store

FIXTURES = Path(__file__).parent / "fixtures" / "batch"


def test_a_paper_whose_authors_withdrew_it_is_left_out_of_the_batch():
    chosen = batch_papers(Store(FIXTURES / "catalog").data_files(), date(2026, 6, 5))
    assert [paper["title"] for paper in chosen.withdrawn] == ["Answer Presence Drives RAG Rewriting Gains"]


def test_a_withdrawal_is_told_from_the_comments_of_the_latest_version_as_arxiv_shows_it():
    rows = rows_in(FIXTURES / "withdrawals.jsonl")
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
        try:
            papers = batch_papers(files, day).papers
        except BatchError:
            continue
        for paper in papers:
            found.setdefault(paper["id"], []).append(day)
    return found


def test_a_paper_held_back_and_announced_months_later_is_in_the_batch_whose_announcement_carried_it():
    assert batch_days()["2612.17348"] == [date(2026, 12, 14)]
    assert batch_days()["2612.22964"] == [date(2026, 12, 16)]


def test_a_paper_announced_a_day_later_than_its_submission_time_implies_is_in_the_batch_of_its_announcement():
    assert batch_days()["2612.23065"] == [date(2026, 12, 16)]


def test_a_paper_from_kaggle_is_in_the_batch_of_its_submission_time_since_kaggle_dates_a_paper_by_its_last_change():
    assert batch_days()["2612.15625"] == [date(2026, 12, 10)]


def test_a_paper_the_catalog_first_holds_at_its_second_version_is_in_the_batch_of_the_day_it_was_first_seen():
    assert batch_days()["2612.25536"] == [date(2026, 12, 18)]


def test_a_weekday_the_catalog_holds_no_announcement_of_though_it_holds_later_days_is_a_day_arxiv_made_none():
    with pytest.raises(BatchError, match="arXiv made no announcement on 2026-12-17") as raised:
        batch_papers(Store(FIXTURES / "announced").data_files(), date(2026, 12, 17))
    assert not isinstance(raised.value, CatalogBehindError)


def test_a_weekday_after_the_last_day_the_catalog_holds_is_told_as_not_yet_in_the_catalog():
    with pytest.raises(CatalogBehindError, match="up to 2026-12-18, so not the batch of 2026-12-21 yet"):
        batch_papers(Store(FIXTURES / "announced").data_files(), date(2026, 12, 21))
