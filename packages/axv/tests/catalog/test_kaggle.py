import json
import re
import zipfile
from datetime import UTC, date, datetime

import pytest

from axv.catalog.config import Scope
from axv.catalog.kaggle import MEMBER, SnapshotError, earliest_id_month, read_snapshot, record_from, require_snapshot
from axv.catalog.record import Record

SCOPE = Scope(frozenset({"cs.LG", "cs.CL"}), date(2026, 1, 1))


def item(**changes):
    return {
        "id": "2606.01234",
        "submitter": "Ada Lovelace",
        "authors": "Ada Lovelace, Alan Turing",
        "title": "A Title",
        "comments": None,
        "journal-ref": None,
        "doi": None,
        "report-no": None,
        "categories": "math.OC cs.LG",
        "license": "http://creativecommons.org/licenses/by/4.0/",
        "abstract": "First paragraph.\n  Second paragraph.",
        "versions": [{"version": "v1", "created": "Tue, 02 Jun 2026 17:30:00 GMT"}],
        "update_date": "2026-06-04",
        "authors_parsed": [["Lovelace", "Ada", ""], ["Turing", "Alan", ""]],
    } | changes


def kept(**changes):
    record = record_from(item(**changes), SCOPE)
    assert record is not None
    return record


def test_a_paper_with_one_version_becomes_that_version():
    assert record_from(item(), SCOPE) == Record(
        id="2606.01234",
        version=1,
        submitted=datetime(2026, 6, 2, 17, 30, tzinfo=UTC),
        first_submitted=datetime(2026, 6, 2, 17, 30, tzinfo=UTC),
        oai_datestamp=date(2026, 6, 4),
        title="A Title",
        authors="Ada Lovelace, Alan Turing",
        abstract="First paragraph.\nSecond paragraph.",
        cats=("math.OC", "cs.LG"),
        comments=None,
        license="http://creativecommons.org/licenses/by/4.0/",
        journal_ref=None,
        doi=None,
        source="kaggle",
    )


def test_a_paper_with_several_versions_becomes_its_highest_version():
    listed = [
        {"version": "v3", "created": "Mon, 14 Sep 2026 08:00:00 GMT"},
        {"version": "v1", "created": "Tue, 02 Jun 2026 17:30:00 GMT"},
        {"version": "v2", "created": "Wed, 01 Jul 2026 09:00:00 GMT"},
    ]
    record = kept(versions=listed, update_date="2026-09-15")
    assert (record.version, record.submitted, record.first_submitted, record.oai_datestamp) == (
        3,
        datetime(2026, 9, 14, 8, 0, tzinfo=UTC),
        datetime(2026, 6, 2, 17, 30, tzinfo=UTC),
        date(2026, 9, 15),
    )
    assert record.problems() == []


def test_text_is_cleaned_and_blank_optional_fields_are_absent():
    record = kept(title="A Title on\n  Two Lines", authors=" Ada  Lovelace ", comments=" 12 pages ", doi="", **{"journal-ref": "  "})
    assert (record.title, record.authors, record.comments, record.doi, record.journal_ref) == ("A Title on Two Lines", "Ada Lovelace", "12 pages", None, None)


def test_a_paper_outside_the_scope_gives_nothing():
    assert record_from(item(categories="math.OC stat.ML"), SCOPE) is None
    assert record_from(item(versions=[{"version": "v1", "created": "Wed, 31 Dec 2025 22:28:46 GMT"}]), SCOPE) is None
    assert record_from(item(versions=[]), SCOPE) is None


def test_scope_is_judged_by_the_first_version_not_the_latest():
    listed = [{"version": "v1", "created": "Wed, 31 Dec 2025 22:28:46 GMT"}, {"version": "v2", "created": "Mon, 05 Jan 2026 10:00:00 GMT"}]
    assert record_from(item(versions=listed), SCOPE) is None


def test_missing_required_content_is_left_for_the_record_to_report():
    assert kept(title=None, abstract=" \n ").problems() == ["title is empty", "abstract is empty"]


def line(**changes):
    return json.dumps(item(**changes), separators=(",", ":")) + "\n"


REVISED = [{"version": "v1", "created": "Tue, 02 Jun 2026 17:30:00 GMT"}, {"version": "v2", "created": "Mon, 08 Jun 2026 09:00:00 GMT"}]
SNAPSHOT_TEXT = (
    line() + line(id="2606.01235", categories="math.OC") + line(id="2606.01236", title="", versions=REVISED) + line(id="2606.01237", update_date="2026-06-09")
)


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
    assert snapshot.scanned == 4
    assert [record.id for record in snapshot.records] == ["2606.01234", "2606.01237"]
    assert snapshot.invalid == {"2606.01236v2": ["title is empty"]}
    assert snapshot.latest_datestamp == date(2026, 6, 9)
    assert len(reports) == 4
    assert reports == sorted(reports)
    assert reports[-1] == (len(SNAPSHOT_TEXT), len(SNAPSHOT_TEXT))


def test_a_snapshot_without_any_record_in_scope_has_no_latest_datestamp(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path), Scope(frozenset({"cs.CV"}), date(2026, 1, 1)), unwatched)
    assert (snapshot.scanned, snapshot.records, snapshot.invalid, snapshot.latest_datestamp) == (4, [], {}, None)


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


@pytest.mark.parametrize("text", ["not json\n", "[1, 2]\n", "\n", json.dumps(item()) + "\n", '{"title":"A Title","id":"2606.01234"}\n'])
def test_a_line_that_does_not_start_with_the_id_is_refused_with_its_number(tmp_path, text):
    with pytest.raises(SnapshotError, match=re.escape('snapshot.json: line 2 does not start with {"id":"')):
        read_snapshot(json_file(tmp_path, line() + text), SCOPE, unwatched)


@pytest.mark.parametrize(
    "text", [line(versions=None), '{"id":"2606.01234", broken\n', line(update_date="June 4"), line(versions=[{"version": "v1", "created": "sometime"}])]
)
def test_a_line_that_cannot_be_read_is_reported_with_its_number_and_the_rest_is_kept(tmp_path, text):
    snapshot = read_snapshot(json_file(tmp_path, line() + text + line(id="2606.01239")), SCOPE, unwatched)
    assert snapshot.invalid == {"line 2": ["cannot be read as a record in the arXivRaw format"]}
    assert (snapshot.scanned, [record.id for record in snapshot.records]) == (3, ["2606.01234", "2606.01239"])


def test_a_line_outside_the_categories_is_skipped_before_anything_else_of_it_is_read(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path, line(categories="math.OC", update_date="June 4") + line()), SCOPE, unwatched)
    assert (snapshot.scanned, snapshot.invalid, [record.id for record in snapshot.records]) == (2, {}, ["2606.01234"])


@pytest.mark.parametrize(
    "skipped", ['{"id":"hep-th/9901001", never parsed\n', '{"id":"0704.0001", never parsed\n', '{"id":"2511.99999", never parsed\n', line(id="2511.99999")]
)
def test_ids_from_before_the_month_ahead_of_the_start_are_skipped_without_parsing(tmp_path, skipped):
    snapshot = read_snapshot(json_file(tmp_path, skipped + line()), SCOPE, unwatched)
    assert (snapshot.scanned, [record.id for record in snapshot.records]) == (2, ["2606.01234"])


def test_an_id_from_the_month_ahead_of_the_start_is_still_parsed(tmp_path):
    snapshot = read_snapshot(json_file(tmp_path, line(id="2512.99999")), SCOPE, unwatched)
    assert [record.id for record in snapshot.records] == ["2512.99999"]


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
    old = line(id="cs/0301001", versions=[{"version": "v1", "created": "Mon, 06 Jan 2003 10:00:00 GMT"}])
    snapshot = read_snapshot(json_file(tmp_path, old + line()), early, unwatched)
    assert [record.id for record in snapshot.records] == ["cs/0301001", "2606.01234"]
