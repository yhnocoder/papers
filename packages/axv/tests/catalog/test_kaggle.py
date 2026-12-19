import json
import re
import zipfile
from datetime import UTC, date, datetime

import pytest
from support.edits import edited
from support.kaggle_samples import sample_text, sampled, snapshot_line

from axv.catalog.config import Scope
from axv.catalog.kaggle import MEMBER, SnapshotError, earliest_id_month, read_snapshot, record_from, require_snapshot
from axv.catalog.record import Record

SCOPE = Scope(frozenset({"cs.LG", "cs.CL", "cs.NA"}), date(2025, 12, 1))
ONE_VERSION = "2601.00007"
TWO_VERSIONS = "2601.00005"
OTHER_FIELD = "2601.00006"
EARLY_THEN_REVISED = "2601.00004"
INDENTED_ABSTRACT = "2601.00010"
TITLED_LATER = "2601.00009"


def kept(paper, scope=SCOPE, **changes):
    record = record_from(sampled(paper, **changes), scope)
    assert record is not None
    return record


def test_a_paper_with_one_version_becomes_that_version():
    submitted = datetime(2025, 12, 18, 20, 3, 32, tzinfo=UTC)
    assert record_from(sampled(ONE_VERSION), SCOPE) == Record(
        id=ONE_VERSION,
        version=1,
        submitted=submitted,
        first_submitted=submitted,
        oai_datestamp=date(2026, 1, 5),
        title="Yahtzee: Reinforcement Learning Techniques for Stochastic Combinatorial Games",
        authors="Nicholas A. Pape",
        abstract=sampled(ONE_VERSION)["abstract"],
        cats=("cs.LG", "cs.AI"),
        comments="20 pages, 19 figures",
        license="http://creativecommons.org/licenses/by/4.0/",
        journal_ref=None,
        doi=None,
        source="kaggle",
    )


def test_a_paper_with_several_versions_becomes_its_highest_version():
    record = kept(TWO_VERSIONS)
    assert (record.version, record.submitted, record.first_submitted, record.oai_datestamp) == (
        2,
        datetime(2026, 1, 14, 2, 17, 36, tzinfo=UTC),
        datetime(2025, 12, 7, 3, 49, 54, tzinfo=UTC),
        date(2026, 1, 15),
    )
    assert record.problems() == []


def test_text_is_cleaned_and_blank_optional_fields_are_absent():
    item = sampled(INDENTED_ABSTRACT)
    spread = {
        "title": edited(item["title"], ": ", ":\n  "),
        "authors": f" {edited(item['authors'], ' ', '  ')} ",
        "comments": f" {item['comments']} ",
        "doi": "",
        "journal-ref": "  ",
    }
    record = kept(INDENTED_ABSTRACT, Scope(frozenset({"quant-ph"}), SCOPE.start), **spread)
    assert (record.title, record.authors, record.comments, record.doi, record.journal_ref) == (
        item["title"],
        item["authors"],
        item["comments"],
        None,
        None,
    )
    assert record.abstract.count("\n") == 1
    assert "collapse postulate.\n[1] Luigi E. Picasso" in record.abstract


def test_a_paper_outside_the_scope_gives_nothing():
    assert record_from(sampled(OTHER_FIELD), SCOPE) is None
    assert record_from(sampled(ONE_VERSION, versions=[]), SCOPE) is None


def test_scope_is_judged_by_the_first_version_not_the_latest():
    assert record_from(sampled(EARLY_THEN_REVISED), SCOPE) is None
    assert kept(EARLY_THEN_REVISED, Scope(SCOPE.categories, date(2025, 11, 1))).version == 2


def test_missing_required_content_is_left_for_the_record_to_report():
    assert kept(ONE_VERSION, title=None, abstract=" \n ").problems() == ["title is empty", "abstract is empty"]


def line_of(paper, **changes):
    return snapshot_line(sampled(paper, **changes))


SNAPSHOT_TEXT = edited(sample_text(), line_of(TITLED_LATER), line_of(TITLED_LATER, title=""))


def json_file(tmp_path, text=SNAPSHOT_TEXT):
    path = tmp_path / "snapshot.json"
    path.write_text(text)
    return path


def zip_file(tmp_path, text=SNAPSHOT_TEXT):
    path = tmp_path / "archive.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(MEMBER, text)
    return path


def unwatched(done, total):
    pass


@pytest.mark.parametrize("stored", [json_file, zip_file])
def test_reads_a_whole_snapshot_from_the_json_file_or_the_zip_around_it(tmp_path, stored):
    reports = []
    snapshot = read_snapshot(stored(tmp_path), SCOPE, lambda done, total: reports.append((done, total)))
    assert snapshot.scanned == 10
    assert [record.id for record in snapshot.records] == [TWO_VERSIONS, ONE_VERSION]
    assert snapshot.invalid == {f"{TITLED_LATER}v2": ["title is empty"]}
    assert snapshot.latest_datestamp == date(2026, 1, 15)
    assert len(reports) == 10
    assert reports == sorted(reports)
    assert reports[-1] == (len(SNAPSHOT_TEXT.encode()), len(SNAPSHOT_TEXT.encode()))


def test_a_snapshot_without_any_record_in_scope_has_no_latest_datestamp(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path), Scope(frozenset({"cs.CV"}), SCOPE.start), unwatched)
    assert (snapshot.scanned, snapshot.records, snapshot.invalid, snapshot.latest_datestamp) == (10, [], {}, None)


def test_requiring_a_snapshot_accepts_both_forms_and_refuses_what_cannot_be_opened(tmp_path):
    require_snapshot(json_file(tmp_path))
    require_snapshot(zip_file(tmp_path))
    with pytest.raises(FileNotFoundError):
        require_snapshot(tmp_path / "absent.json")
    other = tmp_path / "other.zip"
    with zipfile.ZipFile(other, "w") as archive:
        archive.writestr("something-else.json", SNAPSHOT_TEXT)
    with pytest.raises(SnapshotError, match=re.escape("does not contain arxiv-metadata-oai-snapshot.json")):
        require_snapshot(other)


def test_a_zip_without_the_snapshot_inside_is_refused(tmp_path):
    path = tmp_path / "other.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("something-else.json", SNAPSHOT_TEXT)
    with pytest.raises(SnapshotError, match=re.escape("does not contain arxiv-metadata-oai-snapshot.json")):
        read_snapshot(path, SCOPE, unwatched)


@pytest.mark.parametrize(
    "text",
    [
        "not json\n",
        "[1, 2]\n",
        "\n",
        json.dumps(sampled(ONE_VERSION)) + "\n",
        json.dumps({"title": sampled(ONE_VERSION)["title"]} | sampled(ONE_VERSION), separators=(",", ":")) + "\n",
    ],
)
def test_a_line_that_does_not_start_with_the_id_is_refused_with_its_number(tmp_path, text):
    with pytest.raises(SnapshotError, match=re.escape('snapshot.json: line 2 does not start with {"id":"')):
        read_snapshot(json_file(tmp_path, line_of(TWO_VERSIONS) + text), SCOPE, unwatched)


@pytest.mark.parametrize(
    "text",
    [
        line_of(ONE_VERSION, versions=None),
        line_of(ONE_VERSION)[:40] + "\n",
        line_of(ONE_VERSION, update_date="June 4"),
        line_of(ONE_VERSION, versions=[{"version": "v1", "created": "sometime"}]),
    ],
)
def test_a_line_that_cannot_be_read_is_reported_with_its_number_and_the_rest_is_kept(tmp_path, text):
    snapshot = read_snapshot(json_file(tmp_path, line_of(TWO_VERSIONS) + text + line_of(TITLED_LATER)), SCOPE, unwatched)
    assert snapshot.invalid == {"line 2": ["cannot be read as a record in the arXivRaw format"]}
    assert (snapshot.scanned, [record.id for record in snapshot.records]) == (3, [TWO_VERSIONS, TITLED_LATER])


def test_a_line_outside_the_categories_is_skipped_before_anything_else_of_it_is_read(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path, line_of(OTHER_FIELD, update_date="June 4") + line_of(ONE_VERSION)), SCOPE, unwatched)
    assert (snapshot.scanned, snapshot.invalid, [record.id for record in snapshot.records]) == (2, {}, [ONE_VERSION])


@pytest.mark.parametrize(
    "skipped",
    [
        '{"id":"hep-th/9901001", never parsed\n',
        '{"id":"0704.0001", never parsed\n',
        '{"id":"2510.99999", never parsed\n',
        line_of(ONE_VERSION, id="2510.99999"),
    ],
)
def test_ids_from_before_the_month_ahead_of_the_start_are_skipped_without_parsing(tmp_path, skipped):
    snapshot = read_snapshot(json_file(tmp_path, skipped + line_of(ONE_VERSION)), SCOPE, unwatched)
    assert (snapshot.scanned, [record.id for record in snapshot.records]) == (2, [ONE_VERSION])


def test_an_id_from_the_month_ahead_of_the_start_is_still_parsed(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path, line_of(ONE_VERSION, id="2511.99999")), SCOPE, unwatched)
    assert [record.id for record in snapshot.records] == ["2511.99999"]


@pytest.mark.parametrize(
    ("start", "month"),
    [
        (date(2026, 1, 1), b"2512"),
        (date(2026, 1, 31), b"2512"),
        (date(2026, 3, 15), b"2602"),
        (date(2030, 12, 1), b"3011"),
        (date(2007, 5, 1), b"0704"),
        (date(2100, 1, 31), b"9912"),
    ],
)
def test_the_earliest_id_month_is_the_month_ahead_of_the_start(start, month):
    assert earliest_id_month(start) == month


@pytest.mark.parametrize("start", [date(2007, 4, 30), date(2000, 1, 1), date(1995, 6, 1), date(2100, 2, 1)])
def test_ids_say_nothing_about_a_start_outside_the_years_of_numbered_ids(start):
    assert earliest_id_month(start) is None


def test_with_an_early_start_no_line_is_skipped_by_its_id(tmp_path):
    early = Scope(frozenset({"cs.LG"}), date(2000, 1, 1))
    old = line_of(ONE_VERSION, id="cs/0301001", versions=[{"version": "v1", "created": "Mon, 06 Jan 2003 10:00:00 GMT"}])
    snapshot = read_snapshot(json_file(tmp_path, old + line_of(ONE_VERSION)), early, unwatched)
    assert [record.id for record in snapshot.records] == ["cs/0301001", ONE_VERSION]
