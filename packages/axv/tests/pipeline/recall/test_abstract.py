import json
from datetime import date
from pathlib import Path

from axv.batch import batch_papers
from axv.catalog.store import Store
from axv.pipeline.recall.abstract import in_judging_order

FIXTURES = Path(__file__).parents[2] / "fixtures" / "pipeline" / "recall"
CATALOG = Path(__file__).parents[2] / "fixtures" / "batch" / "catalog"


def test_the_batch_of_a_day_is_what_the_old_recall_chose_from_the_catalog_in_the_same_order():
    chosen = [json.loads(line)["id"] for line in (FIXTURES / "batch-2026-06-04.jsonl").read_text().splitlines()]
    papers = batch_papers(Store(CATALOG).data_files(), date(2026, 6, 4))
    assert [paper["id"] for paper in in_judging_order(papers.papers, date(2026, 6, 4))] == chosen
