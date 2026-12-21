import json
from datetime import date
from pathlib import Path

from axv.batch import batch_papers
from axv.catalog.store import Store

FIXTURES = Path(__file__).parents[2] / "fixtures" / "pipeline" / "recall"
CATALOG = Path(__file__).parents[2] / "fixtures" / "batch" / "catalog"


def test_the_batch_of_a_day_is_what_the_old_recall_chose_from_the_catalog():
    chosen = [json.loads(line)["id"] for line in (FIXTURES / "batch-2026-06-05.jsonl").read_text().splitlines()]
    papers = batch_papers(Store(CATALOG).data_files(), date(2026, 6, 5))
    assert sorted(paper["id"] for paper in papers.papers) == sorted(chosen)
