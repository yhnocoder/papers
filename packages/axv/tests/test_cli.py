import io
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from support import oai_pages, offline
from support.boundary import unprepared
from support.offline import NOW

from axv.cli import main, parser
from axv.common.web import Reply

CONFIG = '[catalog]\ncategories = ["cs.LG"]\nstart = 2026-01-01\n'


def record(**changes):
    return {
        "id": "2606.01234",
        "authors": "Ada Lovelace",
        "title": "A Title",
        "comments": None,
        "journal-ref": None,
        "doi": None,
        "categories": "cs.LG",
        "license": None,
        "abstract": "An abstract.",
        "versions": [{"version": "v1", "created": "Tue, 02 Jun 2026 17:30:00 GMT"}],
        "update_date": "2026-06-04",
    } | changes


IMPORT = ["catalog", "import", "kaggle", "snapshot.json", "--dir", "built"]


@dataclass(frozen=True)
class Run:
    code: int
    stdout: str
    stderr: str
    folder: Path
    requests: list[str]
    pauses: list[float]
    allowed: set[float]


def run(tmp_path, arguments, records=(), config: str | None = CONFIG, responses=(), **variables: str):
    folder = tmp_path / "repo" / "packages" / "axv"
    folder.mkdir(parents=True, exist_ok=True)
    if config is not None:
        (tmp_path / "repo" / "axv.toml").write_text(config)
    (folder / "snapshot.json").write_text("".join(json.dumps(each, separators=(",", ":")) + "\n" for each in records))
    stdout, stderr = io.StringIO(), io.StringIO()
    waiting = list(responses)
    requests, pauses, allowed = [], [], set()

    def fetch(url, seconds):
        requests.append(url)
        allowed.add(seconds)
        if not waiting:
            raise unprepared(f"arXiv was asked for {url} after every prepared answer was used")
        answer = waiting.pop(0)
        return answer if isinstance(answer, Reply) else Reply(url, 200, answer)

    environment = offline.environment(folder, tmp_path / "home", variables=variables, stdout=stdout, stderr=stderr, fetch=fetch, pause=pauses.append)
    code = main(arguments, environment)
    return Run(code, stdout.getvalue(), stderr.getvalue(), folder, requests, pauses, allowed)


def test_import_kaggle_builds_a_catalog_and_reports_it(tmp_path):
    ran = run(tmp_path, IMPORT, [record(id="2606.01236", update_date="2026-06-09"), record(id="2606.01235", categories="math.OC"), record()])
    built = ran.folder / "built"
    summary = {
        "scanned": 3,
        "records": 2,
        "latest_datestamp": "2026-06-09",
        "invalid": {"count": 0},
        "dry_run": False,
        "files": [str(built / "data" / "base-2026-06-09.parquet"), str(built / "state.json")],
    }
    assert (ran.code, ran.stderr) == (0, "")
    assert json.loads(ran.stdout) == summary
    assert ran.stdout.count("\n") == 1
    assert sorted(path.name for path in (ran.folder / "built").iterdir()) == ["data", "state.json"]
    assert [row["id"] for row in pq.read_table(ran.folder / "built" / "data" / "base-2026-06-09.parquet").to_pylist()] == ["2606.01234", "2606.01236"]
    assert json.loads((ran.folder / "built" / "state.json").read_text()) == {
        "last_run": {"command": "import kaggle", "result": "ok", "at": "2026-12-14T09:30:00+00:00", "detail": summary},
    }


def test_a_dry_run_names_the_files_without_reading_the_data_or_writing_anything(tmp_path):
    ran = run(tmp_path, [*IMPORT, "--dry-run"], [record(id="2606.01235", abstract="")])
    built = ran.folder / "built"
    assert (ran.code, ran.stderr) == (0, "")
    assert json.loads(ran.stdout) == {"dry_run": True, "files": [str(built / "data" / "base-<date>.parquet"), str(built / "state.json")]}
    assert not built.exists()


def test_a_dry_run_is_refused_where_the_real_run_would_be_before_reading(tmp_path):
    run(tmp_path, IMPORT, [record()])
    failed(run(tmp_path, [*IMPORT, "--dry-run"], [record()]), "already holds a catalog")
    failed(run(tmp_path / "config", [*IMPORT, "--dry-run"], [record()], config=None), "no axv.toml in ")
    failed(run(tmp_path / "file", ["catalog", "import", "kaggle", "absent.json", "--dir", "built", "--dry-run"], [record()]), "absent.json")


def test_invalid_records_are_left_out_and_summed_up_and_the_exit_code_is_3(tmp_path):
    broken = [record(id=f"2606.{number:05}", abstract="", title="" if number % 2 else "A Title") for number in range(1, 14)]
    ran = run(tmp_path, IMPORT, [record(), *broken])
    reported = json.loads(ran.stdout)
    assert ran.code == 3
    assert (reported["records"], reported["invalid"]["count"]) == (1, 13)
    assert reported["invalid"]["problems"] == {"abstract is empty": 13, "title is empty": 7}
    assert reported["invalid"]["examples"][:2] == ["2606.00001v1: title is empty; abstract is empty", "2606.00002v1: abstract is empty"]
    assert len(reported["invalid"]["examples"]) == 10
    assert pq.read_table(ran.folder / "built" / "data" / "base-2026-06-04.parquet").num_rows == 1


def test_config_can_be_named_on_the_command_line(tmp_path):
    (tmp_path / "other.toml").write_text('[catalog]\ncategories = ["math.OC"]\nstart = 2026-01-01\n')
    ran = run(tmp_path, [*IMPORT, "--config", str(tmp_path / "other.toml")], [record(categories="math.OC")], config=None)
    assert ran.code == 0
    assert json.loads(ran.stdout)["records"] == 1


def failed(ran, complaint):
    assert ran.code == 1
    assert ran.stdout == ""
    *progress, reason = ran.stderr.splitlines(keepends=True)
    assert reason.startswith("axv: ")
    assert complaint in reason
    assert not any(line.startswith(("axv: ", "Traceback", " ")) for line in progress)


@pytest.mark.parametrize(
    ("arguments", "config", "complaint"),
    [
        (IMPORT, None, "axv: no axv.toml in "),
        (IMPORT, "[catalog]\nstart = 2026-01-01\n", "axv.toml: [catalog] categories must be a list"),
        (["catalog", "import", "kaggle", "absent.json", "--dir", "built"], CONFIG, "absent.json"),
        (IMPORT, '[catalog]\ncategories = ["cs.CV"]\nstart = 2026-01-01\n', "snapshot.json: no valid record is in scope"),
    ],
)
def test_failures_are_one_line_on_stderr_and_exit_with_1_and_build_nothing(tmp_path, arguments, config, complaint):
    ran = run(tmp_path, arguments, [record()], config=config)
    failed(ran, complaint)
    assert not (ran.folder / "built").exists()


def test_a_folder_that_already_holds_a_catalog_is_refused_with_the_way_to_start_over(tmp_path):
    first = run(tmp_path, IMPORT, [record()])
    again = run(tmp_path, IMPORT, [record(), record(id="2606.01235")])
    failed(again, f"built already holds a catalog; import only writes into an empty folder. To start over: rm -r {first.folder / 'built'}\n")
    assert pq.read_table(first.folder / "built" / "data" / "base-2026-06-04.parquet").num_rows == 1


def test_a_folder_with_anything_else_in_it_is_refused_without_a_command_to_copy(tmp_path):
    (tmp_path / "repo" / "packages" / "axv" / "built").mkdir(parents=True)
    (tmp_path / "repo" / "packages" / "axv" / "built" / "notes.txt").write_text("keep me")
    ran = run(tmp_path, IMPORT, [record()])
    failed(ran, "built is not empty; import only writes into an empty folder, or one that does not exist yet\n")
    assert "rm" not in ran.stderr


def test_an_existing_empty_folder_is_accepted(tmp_path):
    (tmp_path / "repo" / "packages" / "axv" / "built").mkdir(parents=True)
    assert run(tmp_path, IMPORT, [record()]).code == 0


def test_sql_reads_the_catalog_that_import_built(tmp_path):
    run(tmp_path, IMPORT, [record(), record(id="2606.01236", update_date="2026-06-09")])
    ran = run(tmp_path, ["catalog", "sql", "--dir", "built", "--format", "jsonl", "select id, kind, oai_datestamp from catalog order by id"], [])
    assert (ran.code, ran.stderr) == (0, "")
    assert [json.loads(line) for line in ran.stdout.splitlines()] == [
        {"id": "2606.01234", "kind": "new", "oai_datestamp": "2026-06-04"},
        {"id": "2606.01236", "kind": "new", "oai_datestamp": "2026-06-09"},
    ]


def test_without_a_named_folder_every_command_uses_the_same_default_one(tmp_path):
    default = tmp_path / "home" / ".cache" / "axv" / "catalog" / "v2026-12-14"
    built = run(tmp_path, ["catalog", "import", "kaggle", "snapshot.json"], [record()])
    assert json.loads(built.stdout)["files"] == [str(default / "data" / "base-2026-06-04.parquet"), str(default / "state.json")]
    harvested = run(tmp_path, ["catalog", "harvest"], responses=[oai_pages.page(UNSEEN)])
    assert json.loads(harvested.stdout)["files"] == [str(default / "data" / "daily" / "2026-12-14-1.parquet"), str(default / "state.json")]
    assert run(tmp_path, ["catalog", "list", "--date", "2026-12-15"]).stdout.count("\n") == 1
    assert run(tmp_path, ["catalog", "sql", "--format", "csv", "select count(*) as rows from catalog"]).stdout == "rows\n2\n"


def test_sql_draws_a_table_unless_told_otherwise(tmp_path):
    run(tmp_path, IMPORT, [record()])
    ran = run(tmp_path, ["catalog", "sql", "--dir", "built", "select id from catalog"], [])
    assert ran.code == 0
    assert "2606.01234" in ran.stdout
    assert "│" in ran.stdout


def test_sql_finds_the_folder_in_the_config_and_then_in_the_cache(tmp_path):
    configured = CONFIG + 'dir = "packages/axv/built"\n'
    run(tmp_path, IMPORT, [record()], config=configured)
    assert run(tmp_path, ["catalog", "sql", "--format", "csv", "select count(*) as papers from catalog"], [], config=configured).stdout == "papers\n1\n"
    failed(run(tmp_path, ["catalog", "sql", "select 1"], []), f"{tmp_path / 'home' / '.cache' / 'axv' / 'catalog' / 'v2026-12-14'} holds no catalog")


def test_list_gives_the_new_papers_of_a_day_as_jsonl(tmp_path):
    run(tmp_path, IMPORT, [record(), record(id="2606.01236", update_date="2026-06-09"), record(id="2606.01230")])
    ran = run(tmp_path, ["catalog", "list", "--dir", "built", "--date", "2026-06-04"], [])
    assert (ran.code, ran.stderr) == (0, "")
    assert [(row["id"], row["kind"], row["oai_datestamp"]) for row in map(json.loads, ran.stdout.splitlines())] == [
        ("2606.01230", "new", "2026-06-04"),
        ("2606.01234", "new", "2026-06-04"),
    ]


def test_list_of_a_day_without_papers_is_empty_and_succeeds(tmp_path):
    run(tmp_path, IMPORT, [record()])
    assert run(tmp_path, ["catalog", "list", "--dir", "built", "--date", "2026-06-05"], []).stdout == ""
    assert run(tmp_path, ["catalog", "list", "--dir", "built", "--date", "2026-06-04", "--kind", "replacement"], []).stdout == ""


@pytest.mark.parametrize("arguments", [["--date", "June 4"], [], ["--date", "2026-06-04", "--kind", "old"]])
def test_list_needs_a_date_and_a_known_kind(tmp_path, arguments, capsys):
    with pytest.raises(SystemExit) as raised:
        run(tmp_path, ["catalog", "list", "--dir", "built", *arguments], [])
    assert raised.value.code == 2
    assert "usage: axv catalog list" in capsys.readouterr().err


HARVEST = ["catalog", "harvest", "--dir", "built"]
REVISED = oai_pages.record(categories="cs.LG")
UNSEEN = oai_pages.record("2612.20001", versions=oai_pages.FIRST, categories="cs.LG")
MORE = '<resumptionToken expirationDate="2026-12-16T00:00:00Z">skip%3D1300</resumptionToken>'


def harvested_once(tmp_path):
    run(tmp_path, IMPORT, [record()])
    return run(tmp_path, HARVEST, responses=[oai_pages.page(REVISED, UNSEEN)])


def test_harvest_adds_a_daily_file_with_what_the_catalog_lacks_and_reports_it(tmp_path):
    ran = harvested_once(tmp_path)
    built = ran.folder / "built"
    summary = {
        "requested_from": "2026-06-04",
        "dry_run": False,
        "pages": 1,
        "seen": 2,
        "deleted": 0,
        "written": {"2026-12-15": {"new": 1, "replacement": 1}},
        "invalid": {"count": 0},
        "files": [str(built / "data" / "daily" / "2026-12-14-1.parquet"), str(built / "state.json")],
    }
    steps = [
        f"Reading what {built} holds",
        "Requesting the records changed since 2026-06-04 from arXiv",
        "Read page 1 from arXiv, 2 records so far",
        f"Writing {built / 'data' / 'daily' / '2026-12-14-1.parquet'}",
        f"Writing {built / 'state.json'}",
    ]
    assert (ran.code, ran.stderr.splitlines()) == (0, steps)
    assert json.loads(ran.stdout) == summary
    assert ran.requests == ["https://oaipmh.arxiv.org/oai?verb=ListRecords&metadataPrefix=arXivRaw&set=cs&from=2026-06-04"]
    assert ran.allowed == {120.0}
    assert json.loads((built / "state.json").read_text()) == {
        "last_run": {"command": "harvest", "result": "ok", "at": "2026-12-14T09:30:00+00:00", "detail": summary}
    }
    listed = run(tmp_path, ["catalog", "list", "--dir", "built", "--date", "2026-12-15", "--kind", "all"])
    assert [(row["id"], row["version"], row["kind"], row["source"]) for row in map(json.loads, listed.stdout.splitlines())] == [
        ("2606.01234", 2, "replacement", "oai"),
        ("2612.20001", 1, "new", "oai"),
    ]


def test_harvest_continues_from_the_latest_day_it_holds_and_writes_no_file_when_nothing_is_missing(tmp_path):
    harvested_once(tmp_path)
    again = run(tmp_path, HARVEST, responses=[oai_pages.page(REVISED, UNSEEN)])
    summary = json.loads(again.stdout)
    assert (again.code, summary["requested_from"], summary["written"]) == (0, "2026-12-15", {})
    assert summary["files"] == [str(again.folder / "built" / "state.json")]
    assert sorted(path.name for path in (again.folder / "built" / "data" / "daily").iterdir()) == ["2026-12-14-1.parquet"]


def test_a_second_harvest_on_the_same_day_writes_a_second_file(tmp_path):
    harvested_once(tmp_path)
    late = oai_pages.record("2612.20002", versions=oai_pages.FIRST, categories="cs.LG")
    again = run(tmp_path, HARVEST, responses=[oai_pages.page(REVISED, late, following=MORE), oai_pages.page(UNSEEN)])
    assert json.loads(again.stdout)["written"] == {"2026-12-15": {"new": 1, "replacement": 0}}
    assert len(again.requests) == 2
    assert sorted(path.name for path in (again.folder / "built" / "data" / "daily").iterdir()) == ["2026-12-14-1.parquet", "2026-12-14-2.parquet"]
    assert [row["id"] for row in pq.read_table(again.folder / "built" / "data" / "daily" / "2026-12-14-2.parquet").to_pylist()] == ["2612.20002"]


def test_a_dry_run_of_harvest_requests_nothing_keeps_no_record_of_requests_and_names_what_a_run_may_write(tmp_path):
    run(tmp_path, IMPORT, [record()])
    before = (tmp_path / "repo" / "packages" / "axv" / "built" / "state.json").read_text()
    ran = run(tmp_path, [*HARVEST, "--dry-run"])
    built = ran.folder / "built"
    assert (ran.code, ran.requests, ran.pauses) == (0, [], [])
    assert not (tmp_path / "home").exists()
    assert json.loads(ran.stdout) == {
        "requested_from": "2026-06-04",
        "dry_run": True,
        "files": [str(built / "data" / "daily" / "2026-12-14-1.parquet"), str(built / "state.json")],
    }
    assert not (built / "data" / "daily").exists()
    assert (built / "state.json").read_text() == before


def test_a_harvest_that_fails_on_any_page_writes_nothing(tmp_path):
    run(tmp_path, IMPORT, [record()])
    built = tmp_path / "repo" / "packages" / "axv" / "built"
    before = (built / "state.json").read_text()
    ran = run(tmp_path, HARVEST, responses=[oai_pages.page(REVISED, following=MORE), b"<html>Rate exceeded</html>"])
    failed(ran, "the response is not an OAI-PMH document")
    assert not (built / "data" / "daily").exists()
    assert (built / "state.json").read_text() == before


def test_harvest_leaves_out_invalid_records_and_exits_with_3(tmp_path):
    run(tmp_path, IMPORT, [record()])
    ran = run(tmp_path, HARVEST, responses=[oai_pages.page(oai_pages.record(categories="cs.LG", title=" "), UNSEEN)])
    summary = json.loads(ran.stdout)
    assert ran.code == 3
    assert summary["written"] == {"2026-12-15": {"new": 1, "replacement": 0}}
    assert summary["invalid"] == {"count": 1, "problems": {"title is empty": 1}, "examples": ["2606.01234v2: title is empty"]}


def test_a_record_arxiv_sends_broken_does_not_stop_the_harvest(tmp_path):
    run(tmp_path, IMPORT, [record()])
    broken = oai_pages.record("2612.30001", categories="cs.LG", datestamp="2026-12-15T00:00:00Z")
    ran = run(tmp_path, HARVEST, responses=[oai_pages.page(broken, UNSEEN)])
    summary = json.loads(ran.stdout)
    assert ran.code == 3
    assert summary["written"] == {"2026-12-15": {"new": 1, "replacement": 0}}
    assert summary["invalid"]["examples"] == ["2612.30001: cannot be read as a record in the arXivRaw format"]


def test_harvest_needs_a_catalog_to_continue(tmp_path):
    ran = run(tmp_path, HARVEST)
    failed(ran, "holds no catalog; harvest continues one that exists. Build it first with axv catalog import")
    assert ran.requests == []


class ClosedReader(io.StringIO):
    def write(self, _text):
        raise BrokenPipeError


def test_a_reader_that_stops_early_is_not_reported_as_a_failure_of_the_command(tmp_path):
    built = run(tmp_path, IMPORT, [record()])
    stderr = io.StringIO()
    environment = offline.environment(built.folder, tmp_path / "home", stdout=ClosedReader(), stderr=stderr)
    with pytest.raises(BrokenPipeError):
        main(["catalog", "list", "--dir", "built", "--date", "2026-06-04"], environment)
    assert stderr.getvalue() == ""


def test_sql_reports_a_query_that_cannot_run(tmp_path):
    run(tmp_path, IMPORT, [record()])
    ran = run(tmp_path, ["catalog", "sql", "--dir", "built", "select * from nowhere"], [])
    assert (ran.code, ran.stdout) == (1, "")
    assert ran.stderr.startswith("axv: ")
    assert "nowhere" in ran.stderr


def test_a_dry_run_of_sql_runs_nothing_and_names_no_files(tmp_path):
    run(tmp_path, IMPORT, [record()])
    ran = run(tmp_path, ["catalog", "sql", "--dir", "built", "--dry-run", "select * from nowhere"], [])
    assert (ran.code, json.loads(ran.stdout)) == (0, {"dry_run": True, "files": []})


WITHOUT_OPTIONAL_PACKAGES = """
import sys
for name in ("bs4", "lxml", "markdownify", "pymupdf"):
    sys.modules[name] = None
from axv.cli import entry
sys.argv = ["axv", *sys.argv[1:]]
entry()
"""


def without_optional_packages(tmp_path, *arguments):
    command = [sys.executable, "-c", WITHOUT_OPTIONAL_PACKAGES, *arguments]
    return subprocess.run(command, capture_output=True, text=True, check=False, cwd=tmp_path)  # noqa: S603


def test_every_command_is_explained_without_any_optional_package(tmp_path):
    ran = without_optional_packages(tmp_path, "--help")
    assert (ran.returncode, ran.stderr) == (0, "")
    assert all(f"    {command} " in ran.stdout for command in ("catalog", "fetch", "to", "recall", "compose"))


def commands_under(command_parser, words=()):
    yield words
    for action in command_parser._actions:  # noqa: SLF001
        if isinstance(action.choices, dict):
            for name, below in action.choices.items():
                yield from commands_under(below, (*words, name))


@pytest.mark.parametrize("words", list(commands_under(parser())), ids=lambda words: " ".join(["axv", *words]))
def test_the_help_of_every_command_is_shown(tmp_path, words, capsys):
    with pytest.raises(SystemExit) as raised:
        main([*words, "--help"], offline.environment(tmp_path, tmp_path / "home"))
    assert raised.value.code == 0
    assert capsys.readouterr().out.startswith(f"usage: {' '.join(['axv', *words])} ")


def test_the_catalog_is_read_without_any_optional_package(tmp_path):
    built = run(tmp_path, IMPORT, [record()])
    ran = without_optional_packages(built.folder, "catalog", "list", "--dir", "built", "--date", "2026-06-04", "--format", "csv")
    assert (ran.returncode, ran.stderr) == (0, "")
    assert [line.split(",")[:2] for line in ran.stdout.splitlines()] == [["id", "version"], ["2606.01234", "1"]]


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["catalog"],
        ["catalog", "import"],
        ["catalog", "import", "kaggle"],
        ["catalog", "import", "elsewhere", "f"],
    ],
)
def test_incomplete_commands_are_usage_errors(tmp_path, arguments, capsys):
    with pytest.raises(SystemExit) as raised:
        run(tmp_path, arguments, [])
    assert raised.value.code == 2
    assert "usage: axv" in capsys.readouterr().err


REMOTE_CONFIG = CONFIG + '\n[catalog.remote]\nbucket = "papers"\n'
PULL = ["catalog", "pull", "--dir", "copy"]


def published(tmp_path):
    run(tmp_path, IMPORT, [record()])
    run(tmp_path, ["catalog", "harvest", "--dir", "built"], responses=[oai_pages.page(UNSEEN)])
    source = tmp_path / "repo" / "packages" / "axv" / "built"
    target = tmp_path / "remote" / "papers" / "v2026-12-14"
    target.parent.mkdir(parents=True)
    source.rename(target)
    return {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}


def pulled(tmp_path, variables, arguments=PULL):
    return run(tmp_path, arguments, config=REMOTE_CONFIG, **variables)


def test_pull_downloads_the_whole_catalog_into_an_empty_folder(tmp_path):
    variables = published(tmp_path)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    ran = pulled(tmp_path, variables)
    copy = ran.folder / "copy"
    names = ["data/base-2026-06-04.parquet", "data/daily/2026-12-14-1.parquet"]
    assert (ran.code, ran.stderr) == (0, "")
    assert json.loads(ran.stdout) == {
        "remote": "papers/v2026-12-14",
        "downloaded": 2,
        "bytes": sum((remote / name).stat().st_size for name in names),
        "already_there": 0,
        "only_local": [],
        "dry_run": False,
        "files": [str(copy / name) for name in [*names, "state.json"]],
        "latest_datestamp": "2026-12-15",
    }
    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == [*names, "state.json"]
    assert all((copy / name).read_bytes() == (remote / name).read_bytes() for name in names)
    assert json.loads((copy / "state.json").read_text()) == json.loads((remote / "state.json").read_text())
    assert run(tmp_path, ["catalog", "sql", "--dir", "copy", "--format", "csv", "select count(*) as rows from catalog"]).stdout == "rows\n2\n"


def test_pull_again_downloads_only_what_was_added_and_the_state(tmp_path):
    variables = published(tmp_path)
    pulled(tmp_path, variables)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    (remote / "data" / "daily" / "2026-12-15-1.parquet").write_bytes((remote / "data" / "daily" / "2026-12-14-1.parquet").read_bytes())
    (remote / "state.json").write_text('{"last_run": {"command": "harvest", "at": "later"}}')
    ran = pulled(tmp_path, variables)
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["downloaded"], summary["already_there"]) == (0, 1, 2)
    assert summary["files"] == [str(ran.folder / "copy" / "data" / "daily" / "2026-12-15-1.parquet"), str(ran.folder / "copy" / "state.json")]
    assert json.loads((ran.folder / "copy" / "state.json").read_text())["last_run"]["at"] == "later"
    again = json.loads(pulled(tmp_path, variables).stdout)
    assert (again["downloaded"], again["bytes"], again["already_there"]) == (0, 0, 3)


def test_pull_of_a_remote_without_a_state_downloads_the_data_files_and_writes_no_state(tmp_path):
    variables = published(tmp_path)
    (tmp_path / "remote" / "papers" / "v2026-12-14" / "state.json").unlink()
    ran = pulled(tmp_path, variables)
    copy = ran.folder / "copy"
    names = ["data/base-2026-06-04.parquet", "data/daily/2026-12-14-1.parquet"]
    assert (ran.code, ran.stderr) == (0, "")
    assert json.loads(ran.stdout)["files"] == [str(copy / name) for name in names]
    assert sorted(path.relative_to(copy).as_posix() for path in copy.rglob("*") if path.is_file()) == names


def test_pull_dry_run_names_the_files_and_downloads_nothing(tmp_path):
    variables = published(tmp_path)
    ran = pulled(tmp_path, variables, [*PULL, "--dry-run"])
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["dry_run"], summary["downloaded"], len(summary["files"])) == (0, True, 2, 3)
    assert "latest_datestamp" not in summary
    assert not (ran.folder / "copy").exists()


def test_pull_keeps_what_only_the_local_copy_holds_and_names_it(tmp_path):
    variables = published(tmp_path)
    pulled(tmp_path, variables)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    (remote / "data" / "daily" / "2026-12-14-1.parquet").unlink()
    ran = pulled(tmp_path, variables)
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["downloaded"], summary["only_local"]) == (0, 0, ["data/daily/2026-12-14-1.parquet"])
    assert (ran.folder / "copy" / "data" / "daily" / "2026-12-14-1.parquet").exists()


def test_pull_stops_before_downloading_when_a_file_differs(tmp_path):
    variables = published(tmp_path)
    pulled(tmp_path, variables)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    (remote / "data" / "daily" / "2026-12-15-1.parquet").write_bytes(b"new")
    with (remote / "data" / "base-2026-06-04.parquet").open("ab") as changed:
        changed.write(b"more")
    ran = pulled(tmp_path, variables)
    failed(ran, "these files differ between papers/v2026-12-14 and the local folder, though a data file never changes: data/base-2026-06-04.parquet")
    assert not (ran.folder / "copy" / "data" / "daily" / "2026-12-15-1.parquet").exists()


def test_pull_refuses_a_folder_that_holds_something_else(tmp_path):
    variables = published(tmp_path)
    folder = tmp_path / "repo" / "packages" / "axv" / "copy"
    folder.mkdir(parents=True)
    (folder / "notes.txt").write_text("")
    failed(pulled(tmp_path, variables), f"{folder} holds files that do not belong to a catalog")
    assert sorted(path.name for path in folder.iterdir()) == ["notes.txt"]


def test_pull_needs_a_remote_that_holds_a_catalog(tmp_path):
    variables = {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}
    failed(pulled(tmp_path, variables), "papers/v2026-12-14 holds no catalog")


def test_pull_needs_the_bucket_and_the_environment_variables_and_other_commands_do_not(tmp_path):
    failed(run(tmp_path, PULL, AXV_CATALOG_S3_ENDPOINT="x"), "[catalog.remote] bucket must name the bucket that holds the catalog")
    failed(
        pulled(tmp_path, {}),
        "the remote catalog needs the environment variables AXV_CATALOG_S3_ENDPOINT, AXV_CATALOG_S3_ACCESS_KEY_ID, AXV_CATALOG_S3_SECRET_ACCESS_KEY",
    )
    assert run(tmp_path, IMPORT, [record()]).code == 0
    assert run(tmp_path, ["catalog", "list", "--dir", "built", "--date", "2026-06-04"]).code == 0


REMOTE_HARVEST = ["catalog", "harvest", "--remote"]
LATER = oai_pages.record("2612.20002", versions=oai_pages.FIRST, categories="cs.LG")


def test_harvest_remote_reads_and_writes_the_bucket_and_nothing_local(tmp_path):
    variables = published(tmp_path)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    ran = run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG, responses=[oai_pages.page(UNSEEN, LATER)], **variables)
    summary = json.loads(ran.stdout)
    steps = [
        "Reading what papers/v2026-12-14 holds",
        "Requesting the records changed since 2026-12-15 from arXiv",
        "Read page 1 from arXiv, 2 records so far",
        "Writing papers/v2026-12-14/data/daily/2026-12-14-2.parquet",
        "Writing papers/v2026-12-14/state.json",
    ]
    assert (ran.code, ran.stderr.splitlines()) == (0, steps)
    assert summary["files"] == ["papers/v2026-12-14/data/daily/2026-12-14-2.parquet", "papers/v2026-12-14/state.json"]
    assert (summary["requested_from"], summary["written"]) == ("2026-12-15", {"2026-12-15": {"new": 1, "replacement": 0}})
    assert [row["id"] for row in pq.read_table(remote / "data" / "daily" / "2026-12-14-2.parquet").to_pylist()] == ["2612.20002"]
    assert json.loads((remote / "state.json").read_text())["last_run"]["detail"] == summary
    assert sorted(path.name for path in ran.folder.iterdir()) == ["snapshot.json"]
    assert [path.relative_to(tmp_path / "home").as_posix() for path in (tmp_path / "home").rglob("*") if path.is_file()] == [".cache/axv/pacing.json"]


def test_harvest_remote_without_anything_new_writes_only_the_state(tmp_path):
    variables = published(tmp_path)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    ran = run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG, responses=[oai_pages.page(UNSEEN)], **variables)
    assert (ran.code, json.loads(ran.stdout)["files"]) == (0, ["papers/v2026-12-14/state.json"])
    assert sorted(path.name for path in (remote / "data" / "daily").iterdir()) == ["2026-12-14-1.parquet"]
    assert json.loads((remote / "state.json").read_text())["last_run"]["at"] == NOW.isoformat(timespec="seconds")


def test_harvest_remote_dry_run_asks_arxiv_nothing_and_writes_nothing(tmp_path):
    variables = published(tmp_path)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    before = (remote / "state.json").read_text()
    ran = run(tmp_path, [*REMOTE_HARVEST, "--dry-run"], config=REMOTE_CONFIG, **variables)
    expected = {
        "requested_from": "2026-12-15",
        "dry_run": True,
        "files": ["papers/v2026-12-14/data/daily/2026-12-14-2.parquet", "papers/v2026-12-14/state.json"],
    }
    assert (ran.code, json.loads(ran.stdout), ran.requests) == (0, expected, [])
    assert (remote / "state.json").read_text() == before


def test_harvest_remote_needs_a_catalog_in_the_bucket_and_the_way_to_reach_it(tmp_path):
    empty = {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}
    failed(run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG, **empty), "papers/v2026-12-14 holds no catalog; harvest continues one that exists.")
    failed(run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG), "the remote catalog needs the environment variables AXV_CATALOG_S3_ENDPOINT")
    failed(run(tmp_path, REMOTE_HARVEST, **empty), "[catalog.remote] bucket must name the bucket that holds the catalog")


def test_harvest_reads_either_a_folder_or_the_bucket(tmp_path, capsys):
    with pytest.raises(SystemExit) as raised:
        run(tmp_path, ["catalog", "harvest", "--remote", "--dir", "built"])
    assert raised.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err


PUSH = ["catalog", "push", "--dir", "built"]


def built_locally(tmp_path):
    run(tmp_path, IMPORT, [record()])
    run(tmp_path, ["catalog", "harvest", "--dir", "built"], responses=[oai_pages.page(UNSEEN)])
    return {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}


def test_push_uploads_the_whole_catalog_to_a_bucket_that_holds_none(tmp_path):
    variables = built_locally(tmp_path)
    ran = run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    built, remote = ran.folder / "built", tmp_path / "remote" / "papers" / "v2026-12-14"
    names = ["data/base-2026-06-04.parquet", "data/daily/2026-12-14-1.parquet"]
    assert (ran.code, ran.stderr) == (0, "")
    assert json.loads(ran.stdout) == {
        "remote": "papers/v2026-12-14",
        "uploaded": 2,
        "bytes": sum((built / name).stat().st_size for name in names),
        "already_there": 0,
        "dry_run": False,
        "files": [f"papers/v2026-12-14/{name}" for name in [*names, "state.json"]],
    }
    assert sorted(path.relative_to(remote).as_posix() for path in remote.rglob("*") if path.is_file()) == [*names, "state.json"]
    assert all((remote / name).read_bytes() == (built / name).read_bytes() for name in [*names, "state.json"])


def test_push_again_uploads_only_what_was_added_and_writes_nothing_when_nothing_was(tmp_path):
    variables = built_locally(tmp_path)
    run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    state = (remote / "state.json").read_text()
    quiet = run(tmp_path, ["catalog", "harvest", "--dir", "built"], responses=[oai_pages.page(UNSEEN)])
    assert json.loads(quiet.stdout)["written"] == {}
    nothing = json.loads(run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables).stdout)
    assert (nothing["uploaded"], nothing["already_there"], nothing["files"]) == (0, 2, [])
    assert (remote / "state.json").read_text() == state
    run(tmp_path, ["catalog", "harvest", "--dir", "built"], responses=[oai_pages.page(UNSEEN, LATER)])
    added = json.loads(run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables).stdout)
    assert (added["uploaded"], added["already_there"]) == (1, 2)
    assert added["files"] == ["papers/v2026-12-14/data/daily/2026-12-14-2.parquet", "papers/v2026-12-14/state.json"]
    assert (remote / "state.json").read_text() == (quiet.folder / "built" / "state.json").read_text()


def test_push_dry_run_names_the_files_and_uploads_nothing(tmp_path):
    variables = built_locally(tmp_path)
    ran = run(tmp_path, [*PUSH, "--dry-run"], config=REMOTE_CONFIG, **variables)
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["dry_run"], summary["uploaded"], len(summary["files"])) == (0, True, 2, 3)
    assert not (tmp_path / "remote").exists()


def test_push_stops_when_both_sides_wrote_a_file_of_the_same_name(tmp_path):
    variables = built_locally(tmp_path)
    run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    assert run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG, responses=[oai_pages.page(UNSEEN, LATER)], **variables).code == 0
    later = oai_pages.record("2612.20003", versions=oai_pages.FIRST, categories="cs.LG", title="A much longer title than the other one has " * 20)
    run(tmp_path, ["catalog", "harvest", "--dir", "built"], responses=[oai_pages.page(UNSEEN, later)])
    remote = tmp_path / "remote" / "papers" / "v2026-12-14"
    before = {path.name: path.read_bytes() for path in (remote / "data" / "daily").iterdir()}
    ran = run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    failed(ran, "these files differ between papers/v2026-12-14 and the local folder, though a data file never changes: data/daily/2026-12-14-2.parquet")
    assert {path.name: path.read_bytes() for path in (remote / "data" / "daily").iterdir()} == before


def test_push_after_a_remote_harvest_asks_for_a_pull_first_and_then_has_nothing_to_upload(tmp_path):
    variables = built_locally(tmp_path)
    run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    run(tmp_path, REMOTE_HARVEST, config=REMOTE_CONFIG, responses=[oai_pages.page(UNSEEN, LATER)], **variables)
    ran = run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    failed(ran, "lacks files that papers/v2026-12-14 holds, so it is not the whole catalog: data/daily/2026-12-14-2.parquet. Run axv catalog pull first")
    assert run(tmp_path, ["catalog", "pull", "--dir", "built"], config=REMOTE_CONFIG, **variables).code == 0
    assert json.loads(run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables).stdout)["uploaded"] == 0


def test_push_needs_a_local_catalog(tmp_path):
    variables = {"AXV_CATALOG_S3_ENDPOINT": (tmp_path / "remote").as_uri()}
    ran = run(tmp_path, PUSH, config=REMOTE_CONFIG, **variables)
    failed(ran, f"{ran.folder / 'built'} holds no catalog")


def test_harvest_waits_between_pages_and_records_when_arxiv_may_be_asked_again(tmp_path):
    run(tmp_path, IMPORT, [record()])
    more = oai_pages.page(UNSEEN, following=MORE)
    ran = run(tmp_path, HARVEST, responses=[more, more, oai_pages.page(LATER)])
    record_of_requests = json.loads((tmp_path / "home" / ".cache" / "axv" / "pacing.json").read_text())
    assert (ran.code, len(ran.requests), ran.pauses) == (0, 3, [10.0, 20.0])
    assert record_of_requests == {"oaipmh.arxiv.org": {"free_at": NOW.timestamp() + 30.0, "done": 0, "busy": False}}
