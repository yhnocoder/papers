import io
import json
import shutil
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from support import offline
from support.offline import NOW
from support.served import CATALOG, CATALOG_CONFIG, HTML, PAGE, PDF, PDFS, WATERMARK, Arxiv

from axv.catalog.store import SCHEMA
from axv.cli import main


@dataclass(frozen=True)
class Run:
    code: int
    lines: list[dict]
    stderr: str
    requests: list[str]
    allowed: dict[str, float]
    pauses: list[float]
    home: Path
    folder: Path


def fetch(tmp_path, *arguments, arxiv=None, stdin="", config=""):
    folder = tmp_path / "work"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "axv.toml").write_text(config if "[catalog]" in config else config + CATALOG_CONFIG)
    arxiv = arxiv or Arxiv()
    stdout, stderr, pauses = io.StringIO(), io.StringIO(), []
    environment = offline.environment(folder, tmp_path / "home", stdin=io.StringIO(stdin), stdout=stdout, stderr=stderr, fetch=arxiv.fetch, pause=pauses.append)
    code = main(["fetch", *arguments], environment)
    lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
    return Run(code, lines, stderr.getvalue(), arxiv.requests, arxiv.allowed, pauses, tmp_path / "home", folder)


def kept(run):
    papers = run.home / ".cache" / "axv" / "papers"
    return sorted(path.relative_to(papers).as_posix() for path in papers.rglob("*") if path.is_file())


def test_each_target_is_downloaded_into_the_cache_and_told_on_its_own_line(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "2606.02755")
    papers = tmp_path / "home" / ".cache" / "axv" / "papers"
    assert ran.code == 0
    assert ran.lines == [
        {
            "target": "2606.06038v1",
            "ok": True,
            "id": "2606.06038",
            "version": 1,
            "source": "arxiv",
            "cached": False,
            "path": str(papers / "2606.06038v1" / "arxiv.html"),
        },
        {
            "target": "2606.02755",
            "ok": True,
            "id": "2606.02755",
            "version": 1,
            "source": "pdf",
            "cached": False,
            "path": str(papers / "2606.02755v1" / "arxiv.pdf"),
        },
    ]
    assert ran.requests == [HTML + "2606.06038v1", HTML + "2606.02755v1", PDFS + "2606.02755v1"]
    assert ran.allowed == dict.fromkeys(ran.requests, 600.0)
    assert kept(ran) == ["2606.02755v1/arxiv.pdf", "2606.06038v1/arxiv.html"]
    assert ((papers / "2606.06038v1" / "arxiv.html").read_bytes(), (papers / "2606.02755v1" / "arxiv.pdf").read_bytes()) == (PAGE, PDF)
    assert ran.stderr.splitlines() == ["Obtaining 2 papers", "Obtaining 2606.06038v1, after 0 of 2", "Obtaining 2606.02755v1, after 1 of 2"]


def test_requests_to_export_go_three_at_a_time_with_a_second_of_rest_and_the_turns_are_recorded(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "2606.02755", "2606.06514v1", arxiv=Arxiv().without("2606.06514v1"))
    assert ran.requests == [HTML + "2606.06038v1", HTML + "2606.02755v1", PDFS + "2606.02755v1", HTML + "2606.06514v1", PDFS + "2606.06514v1"]
    assert ran.pauses == [1.0, 1.0]
    record = json.loads((ran.home / ".cache" / "axv" / "pacing.json").read_text())
    assert record == {"export.arxiv.org": {"free_at": NOW.timestamp() + 1.0, "done": 2, "busy": False}}


def test_the_configured_folder_is_used_and_an_interval_left_in_an_old_config_changes_nothing(tmp_path):
    asked = ("2606.06038v1", "2606.02755", "2606.06514v1")
    ran = fetch(tmp_path / "old", *asked, config='[papers]\ninterval = 4\ndir = "originals"\n', arxiv=Arxiv().without("2606.06514v1"))
    unconfigured = fetch(tmp_path / "new", *asked, "--dir", "originals", arxiv=Arxiv().without("2606.06514v1"))
    assert (ran.code, ran.requests, ran.pauses) == (unconfigured.code, unconfigured.requests, unconfigured.pauses)
    assert ran.lines[0]["path"] == str(ran.folder / "originals" / "2606.06038v1" / "arxiv.html")
    assert kept(ran) == []


def test_the_folder_named_on_the_command_line_holds_the_downloads(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "--dir", "here")
    assert (ran.code, ran.lines[0]["path"]) == (0, str(ran.folder / "here" / "2606.06038v1" / "arxiv.html"))


def test_a_second_run_takes_everything_from_the_cache_without_a_request(tmp_path):
    fetch(tmp_path, "2606.06038v1", "2606.02755")
    ran = fetch(tmp_path, "2606.06038", "2606.02755v1")
    assert (ran.code, ran.requests, ran.pauses) == (0, [], [])
    assert [(line["target"], line["version"], line["source"], line["cached"]) for line in ran.lines] == [
        ("2606.06038", 1, "arxiv", True),
        ("2606.02755v1", 1, "pdf", True),
    ]


def test_a_target_without_a_version_is_requested_at_the_latest_version_the_catalog_lists_though_the_cache_holds_an_earlier_one(tmp_path):
    fetch(tmp_path, "2606.06038v1")
    second = PAGE.replace(WATERMARK, b"arXiv:2606.06038v2 [cs.CL] 20 Jun 2026")
    arxiv = Arxiv(**{HTML + "2606.06038v2": (200, second, "")})
    ran = fetch(tmp_path, "2606.06038", arxiv=arxiv, config=f'[catalog]\ndir = "{listing_later_version(tmp_path)}"\n')
    assert (ran.code, ran.requests) == (0, [HTML + "2606.06038v2"])
    assert [(line["target"], line["version"], line["cached"]) for line in ran.lines] == [("2606.06038", 2, False)]
    assert kept(ran) == ["2606.06038v1/arxiv.html", "2606.06038v2/arxiv.html"]


def listing_later_version(tmp_path):
    folder = tmp_path / "catalog"
    shutil.copytree(CATALOG, folder)
    listed = pq.read_table(CATALOG / "data" / "base-2026-12-11.parquet").to_pylist()
    later = [row | {"version": 2, "oai_datestamp": date(2026, 6, 20)} for row in listed if row["id"] == "2606.06038"]
    (folder / "data" / "daily").mkdir()
    pq.write_table(pa.Table.from_pylist(later, SCHEMA), folder / "data" / "daily" / "2026-06-20-1.parquet")
    return folder


def test_a_target_without_a_version_that_the_catalog_does_not_list_ends_the_run_before_any_request(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "2606.09999", "2606.08888")
    assert (ran.code, ran.lines, ran.requests) == (1, [], [])
    assert "does not hold 2606.09999, 2606.08888;" in ran.stderr
    assert ran.stderr.endswith("; a target without a version is obtained at the latest version in the catalog\n")


def test_targets_with_their_versions_need_no_catalog(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", config='[catalog]\ndir = "nowhere"\n')
    assert (ran.code, ran.requests) == (0, [HTML + "2606.06038v1"])


def test_refresh_requests_what_the_cache_holds(tmp_path):
    fetch(tmp_path, "2606.06038v1")
    ran = fetch(tmp_path, "2606.06038v1", "--refresh")
    assert (ran.code, ran.requests, ran.lines[0]["cached"]) == (0, [HTML + "2606.06038v1"], False)


def test_targets_are_read_from_standard_input_and_told_as_they_were_written(tmp_path):
    ran = fetch(tmp_path, "-", stdin="https://arxiv.org/abs/2606.06038v1\n\n  2606.02755  \n")
    assert ran.code == 0
    assert [(line["target"], line["id"], line["version"]) for line in ran.lines] == [
        ("https://arxiv.org/abs/2606.06038v1", "2606.06038", 1),
        ("2606.02755", "2606.02755", 1),
    ]


def test_one_target_that_cannot_be_read_ends_the_run_before_any_request(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "-", stdin="2606.02755\nnot-a-paper\n")
    assert (ran.code, ran.lines, ran.requests) == (2, [], [])
    assert ran.stderr == "axv: not-a-paper is not an arXiv identifier or an arXiv address\n"
    assert not ran.home.exists()


def test_only_the_named_sources_are_asked(tmp_path):
    ran = fetch(tmp_path, "2606.02755", "--source", "pdf")
    assert (ran.code, ran.requests, ran.lines[0]["source"]) == (0, [PDFS + "2606.02755v1"], "pdf")
    only_pages = fetch(tmp_path / "other", "2606.02755", "--source", "arxiv")
    assert (only_pages.code, only_pages.requests) == (3, [HTML + "2606.02755v1"])


@pytest.mark.parametrize("names", ["html", "arxiv,ar5iv", ","])
def test_a_source_that_does_not_exist_is_a_mistake_in_the_command(tmp_path, names, capsys):
    with pytest.raises(SystemExit) as raised:
        fetch(tmp_path, "2606.02755", "--source", names)
    assert raised.value.code == 2
    assert "names sources out of arxiv, pdf, separated by commas" in capsys.readouterr().err


def test_a_paper_arxiv_does_not_offer_is_told_as_missed_and_the_rest_is_still_obtained(tmp_path):
    ran = fetch(tmp_path, "2606.09999v2", "2606.06038v1", arxiv=Arxiv().without("2606.09999v2"))
    assert ran.code == 3
    assert ran.lines[0] == {
        "target": "2606.09999v2",
        "ok": False,
        "error": "arXiv does not offer 2606.09999v2: it has no html of it and it has no pdf of it",
    }
    assert (ran.lines[1]["target"], ran.lines[1]["ok"]) == ("2606.06038v1", True)


def test_a_paper_in_trouble_once_is_obtained_at_the_end(tmp_path):
    arxiv = Arxiv().serving(HTML + "2606.06038v1", 500, (200, PAGE, ""))
    ran = fetch(tmp_path, "2606.06038v1", "2606.02755", arxiv=arxiv)
    assert ran.code == 0
    assert [line["target"] for line in ran.lines] == ["2606.02755", "2606.06038v1"]
    assert ran.requests == [HTML + "2606.06038v1", HTML + "2606.02755v1", PDFS + "2606.02755v1", HTML + "2606.06038v1"]


def test_a_refusal_stops_the_run_and_the_remaining_targets_are_not_requested(tmp_path):
    arxiv = Arxiv(**{HTML + "2606.02755v1": 429})
    ran = fetch(tmp_path, "2606.06038v1", "2606.02755", "2606.06038v2", arxiv=arxiv)
    assert ran.code == 1
    assert ran.requests == [HTML + "2606.06038v1", HTML + "2606.02755v1"]
    assert [(line["target"], line["ok"]) for line in ran.lines] == [("2606.06038v1", True), ("2606.02755", False)]
    assert ran.stderr.splitlines()[-1] == (
        "axv: arXiv refused a request: export.arxiv.org answered 429 for https://export.arxiv.org/html/2606.02755v1; "
        "more requests right after a refusal look like an attack to arXiv; nothing more is requested in this run"
    )


def test_arxiv_out_of_reach_stops_the_run_after_three_requests(tmp_path):
    arxiv = Arxiv()
    names = ("2606.00001v1", "2606.00002v1", "2606.00003v1", "2606.00004v1", "2606.00005v1")
    for name in names:
        arxiv.serving(HTML + name, "unreachable")
    ran = fetch(tmp_path, *names, arxiv=arxiv)
    assert ran.code == 1
    assert ran.requests == [HTML + "2606.00001v1", HTML + "2606.00002v1", HTML + "2606.00003v1"]
    assert [(line["target"], line["ok"]) for line in ran.lines] == [("2606.00003v1", False), ("2606.00001v1", False), ("2606.00002v1", False)]
    assert ran.stderr.splitlines()[-1] == (
        "axv: 3 requests in a row failed, the last one because export.arxiv.org could not be reached: timed out; nothing more is requested in this run"
    )


def test_a_dry_run_tells_what_is_kept_and_what_would_be_requested_without_a_request_or_a_file(tmp_path):
    fetch(tmp_path, "2606.06038v1")
    ran = fetch(tmp_path, "2606.06038", "2606.02755", "2606.09999v1", "--dry-run")
    papers = ran.home / ".cache" / "axv" / "papers"
    assert (ran.code, ran.requests, ran.pauses) == (0, [], [])
    assert ran.lines == [
        {
            "target": "2606.06038",
            "dry_run": True,
            "id": "2606.06038",
            "version": 1,
            "source": "arxiv",
            "cached": True,
            "path": str(papers / "2606.06038v1" / "arxiv.html"),
        },
        {"target": "2606.02755", "dry_run": True, "cached": False},
        {"target": "2606.09999v1", "dry_run": True, "cached": False},
    ]
    assert ran.stderr == "2 papers would be requested from export.arxiv.org, in rounds of 3 with 1 second of rest after each\n"
    assert kept(ran) == ["2606.06038v1/arxiv.html"]


def test_a_dry_run_of_a_refresh_counts_what_is_kept_as_requested_and_writes_nothing_at_all(tmp_path):
    ran = fetch(tmp_path, "2606.06038v1", "--dry-run", "--refresh")
    assert (ran.code, ran.lines, ran.requests) == (0, [{"target": "2606.06038v1", "dry_run": True, "cached": False}], [])
    assert not ran.home.exists()
