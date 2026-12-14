from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from axv.catalog.record import Record

FIRST = datetime(2026, 6, 2, 17, 30, tzinfo=UTC)
REVISED = datetime(2026, 9, 14, 8, 0, tzinfo=UTC)

NEW = Record(
    id="2606.01234",
    version=1,
    submitted=FIRST,
    first_submitted=FIRST,
    oai_datestamp=date(2026, 6, 4),
    title="A Title",
    authors="Ada Lovelace, Alan Turing",
    abstract="An abstract.",
    cats=("cs.LG", "cs.AI"),
    comments=None,
    license="http://creativecommons.org/licenses/by/4.0/",
    journal_ref=None,
    doi=None,
    source="oai",
)
REPLACEMENT = replace(NEW, version=3, submitted=REVISED, oai_datestamp=date(2026, 9, 15))


@pytest.mark.parametrize("record", [NEW, REPLACEMENT, replace(REPLACEMENT, source="kaggle", comments="Accepted at a venue")])
def test_well_formed_records_have_no_problems(record):
    assert record.problems() == []


@pytest.mark.parametrize(
    ("record", "problem"),
    [
        (replace(NEW, version=0), "version is below 1"),
        (replace(NEW, submitted=FIRST.replace(tzinfo=None)), "submitted and first_submitted need a time zone"),
        (replace(NEW, submitted=REVISED), "version 1 has a first_submitted different from submitted"),
        (replace(REPLACEMENT, first_submitted=datetime(2026, 9, 15, tzinfo=UTC)), "first_submitted is later than submitted"),
        (replace(NEW, title="  "), "title is empty"),
        (replace(NEW, authors=""), "authors is empty"),
        (replace(NEW, abstract="\n"), "abstract is empty"),
        (replace(NEW, comments=""), "comments is blank instead of absent"),
        (replace(NEW, cats=()), "cats is empty"),
        (replace(NEW, source="oai:2026-06-04"), "source is not one of ['kaggle', 'oai']"),
    ],
)
def test_each_broken_rule_is_reported_alone(record, problem):
    assert record.problems() == [problem]


def test_every_broken_rule_is_reported_together():
    assert len(replace(NEW, version=0, title="", cats=(), source="").problems()) == 4
