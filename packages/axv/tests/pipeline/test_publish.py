import json
import re
import shutil

from support.composing import DAY, FEATURED, OTHER_FEATURED, compose, edition_of, first_plan, laid_out
from support.edits import edited, rows_in
from support.recalling import ran_in
from support.running import COMMITTED
from support.s3 import FakeS3

from axv.pipeline.runtime.results import unpacked

POOL, ZH = "dailypapers-pool", "dailypapers-zh"
REMOTE = {"pipeline": {"remote": {"pool": POOL, "translations": ZH}}}
LABEL = f"date-{DAY}"
READ = "20261218T112856Z"
SAVED_RUNS = {
    "abstract": "20261217T023543Z",
    "main-text": "20261217T031336Z",
    "curate": "20261217T031923Z-2",
    "reading": READ,
    "translate": "20261218T114304Z",
}
TITLES = {"abstract": "Abstract", "main-text": "Main text", "curate": "Curate", "reading": "Reading", "translate": "Translate", "compose": "Compose"}
STEPS = (*SAVED_RUNS, "compose")
WHOLE_PATH = re.compile(r'"(~?/[\w.-]+/|[A-Za-z]:\\\\)')


def composed(tmp_path, s3, *arguments):
    ran = compose(tmp_path, first_plan(), *arguments, variables=s3.variables())
    assert ran.code == 0, ran.stderr
    return ran, json.loads(ran.stdout)


def published(tmp_path, s3, *arguments):
    ran = ran_in(tmp_path, "publish", DAY, *arguments, variables=s3.variables())
    return ran, json.loads(ran.stdout or "{}")


def writes(requests):
    return [request for request in requests if request["method"] in ("PUT", "DELETE")]


def summary_in(s3, step):
    return json.loads(s3.objects[POOL, f"runs/{DAY}/{step}/summary.json"])


def pulled(ran):
    return sorted(line for line in ran.stderr.splitlines() if line.startswith("Pulled") and f" of {DAY} from " in line)


def redone(tmp_path, base, name, paper):
    runs = tmp_path / "data" / "reading" / "runs" / LABEL
    shutil.copytree(runs / base, runs / name)
    (runs / name / "reading" / "published.json").unlink(missing_ok=True)
    described = json.loads((runs / name / "run.json").read_text())
    described |= {"ids": [paper], "started_at": "2026-12-19T00:00:00+00:00", "code": COMMITTED}
    described["reading"]["base"] = f"reading/{LABEL}/{base}"
    (runs / name / "run.json").write_text(json.dumps(described))
    note = runs / name / "reading" / "notes" / paper / "note.md"
    note.write_text(edited(note.read_text(), "\n", "\n\n补一句。\n", 1))
    return runs / name


def two_machines(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    laid_out(first, settings=REMOTE)
    laid_out(second, settings=REMOTE)
    shutil.rmtree(second / "data")
    (second / "home" / ".cache" / "axv" / "glossary.json").unlink()
    return first, second


def test_a_day_goes_to_the_bucket_with_every_result_its_edition_was_made_from_and_a_dry_run_writes_nothing(tmp_path):
    laid_out(tmp_path, settings=REMOTE)
    with FakeS3() as s3:
        _ran, summary = composed(tmp_path, s3)
        ran, _shown = published(tmp_path, s3, "--dry-run")
        assert ran.code == 1
        assert all(f"recall/{LABEL}/{SAVED_RUNS[step]}" in ran.stderr for step in ("abstract", "main-text"))
        assert "--allow-unrecorded" in ran.stderr
        ran, planned = published(tmp_path, s3, "--dry-run", "--allow-unrecorded")
        assert (ran.code, writes(s3.requests)) == (0, [])
        assert planned["results"] == SAVED_RUNS | {"compose": summary["run"]}
        listed = {(write["bucket"], write["key"]) for write in planned["writes"]}
        ran, shown = published(tmp_path, s3, "--allow-unrecorded")
        assert ran.code == 0
        assert {(write["bucket"], write["key"]) for write in shown["writes"]} == listed == set(s3.objects)
        assert [line for line in ran.stderr.splitlines() if not line.startswith("Looking up")] == [
            "Reading the results of 6 runs on this machine",
            f"Reading the summaries of {DAY} in {POOL}",
            "Comparing 6 results with dailypapers-pool",
            f"Writing {len(listed)} objects to the buckets",
            f"Published {len(listed)} writes to the buckets",
        ]
        order = [request["path"].removeprefix(f"/{POOL}/") for request in s3.requests if request["method"] == "PUT"]
        for step in STEPS:
            written = [number for number, key in enumerate(order) if key.startswith(f"runs/{DAY}/{step}/")]
            assert order[max(written)] == f"runs/{DAY}/{step}/summary.json"
        pictures = [number for number, key in enumerate(order) if key.startswith(f"editions/{DAY}/") and key.endswith(".png")]
        assert max(pictures) < order.index(f"editions/{DAY}/edition.json") < order.index("glossary.json")
        assert max(number for number, key in enumerate(order) if key.startswith("runs/")) < min(pictures)
        keys = s3.keys(POOL)
        assert s3.keys(ZH) == [f"papers/{FEATURED}v1/{FEATURED}v1.zh.pdf"]
        assert {step: summary_in(s3, step)["run"] for step in STEPS} == SAVED_RUNS | {"compose": summary["run"]}
        assert {key for key in keys if "/records/" in key} == {f"runs/{DAY}/{step}/records/{run}.tar.gz" for step, run in SAVED_RUNS.items()} | {
            f"runs/{DAY}/compose/records/{summary['run']}.tar.gz"
        }
        results = {key: s3.objects[POOL, key].decode() for key in keys if key.startswith("runs/") and "/records/" not in key}
        assert [key for key, content in results.items() if WHOLE_PATH.search(content) or str(tmp_path) in content] == []
        edition = edition_of(tmp_path, summary)
        assert json.loads(s3.objects[POOL, f"editions/{DAY}/edition.json"]) == edition
        figures = {name for paper in edition["papers"] for tier in ("featured", "interested") if paper[tier] for name in paper[tier]["note"]["figures"]}
        assert {key.removeprefix(f"editions/{DAY}/") for key in keys if key.startswith("editions/")} == {"edition.json", *figures}
        made_from = summary_in(s3, "compose")
        assert {step: held["run"] for step, held in made_from["upstream"].items()} == {
            step: f"{'recall' if step in ('abstract', 'main-text') else step}/{LABEL}/{run}" for step, run in SAVED_RUNS.items()
        }
        assert made_from["runs"][summary["run"]]["commit"] == COMMITTED["commit"]
        notes = summary_in(s3, "reading")
        record = unpacked(s3.objects[POOL, f"runs/{DAY}/reading/records/{READ}.tar.gz"])
        assert {name: record[name] for name in notes["files"]} == {name: s3.objects[POOL, f"runs/{DAY}/reading/{name}"] for name in notes["files"]}
        assert record["summary.json"] == s3.objects[POOL, f"runs/{DAY}/reading/summary.json"]
        composing = unpacked(s3.objects[POOL, f"runs/{DAY}/compose/records/{summary['run']}.tar.gz"])
        assert "inputs.jsonl" in composing
        assert [key for key in keys if key.endswith("inputs.jsonl")] == []
        kept = rows_in(tmp_path / "data" / "curate" / "runs" / LABEL / SAVED_RUNS["curate"] / "curate" / "judgments.jsonl")
        held_rows = [json.loads(line) for line in s3.objects[POOL, f"runs/{DAY}/curate/judgments.jsonl"].decode().splitlines()]
        assert held_rows == [row | {"run": SAVED_RUNS["curate"]} for row in kept]
        before = len(s3.requests)
        ran, shown = published(tmp_path, s3, "--allow-unrecorded")
        assert (ran.code, shown["writes"], writes(s3.requests[before:])) == (0, [], [])
        assert len(shown["unchanged"]) == len(STEPS)


def test_an_empty_machine_composes_the_day_from_the_bucket_with_publish_and_then_from_what_it_pulled_without(tmp_path):
    first, second = two_machines(tmp_path)
    with FakeS3() as s3:
        _ran, summary = composed(first, s3)
        assert published(first, s3, "--allow-unrecorded")[0].code == 0
        ran = compose(second, first_plan(), variables=s3.variables())
        assert (ran.code, ran.calls) == (1, [])
        assert f"this machine holds no complete result of Abstract of {DAY}; make one with axv recall {DAY}, or add --publish" in ran.stderr
        ran, again = composed(second, s3, "--publish")
        held_runs = {**SAVED_RUNS, "compose": summary["run"]}
        assert pulled(ran) == sorted(f"Pulled {TITLES[step]} of {DAY} from {POOL}: run {run}" for step, run in held_runs.items())
        assert edition_of(second, again)["papers"] == edition_of(first, summary)["papers"]
        held = second / "data" / "reading" / "runs" / LABEL / READ / "reading"
        assert sorted(path.name for path in (held / "notes").iterdir()) == sorted(row["id"] for row in rows_in(held / "notes.jsonl"))
        assert summary_in(s3, "compose")["run"] == again["run"]
        before = len(s3.requests)
        ran, _again = composed(second, s3)
        assert pulled(ran) == []
        assert [request for request in s3.requests[before:] if request["path"].startswith(f"/{POOL}/")] == []


def test_a_result_is_refused_when_what_was_made_from_it_would_fall_behind_or_when_the_bucket_moved_on_since_it_started(tmp_path):
    first, second = two_machines(tmp_path)
    with FakeS3() as s3:
        _ran, summary = composed(first, s3)
        assert published(first, s3, "--allow-unrecorded")[0].code == 0
        assert compose(second, {}, "--publish", "--dry-run", variables=s3.variables()).code == 0
        composed(second, s3)
        redo = redone(first, READ, "20261219T000000Z", OTHER_FEATURED)
        before = len(s3.requests)
        ran, _shown = published(first, s3, "--allow-unrecorded")
        assert ran.code == 1
        assert f"Compose ({summary['run']}) was made from a result of Reading that is not the one in place" in ran.stderr
        assert writes(s3.requests[before:]) == []
        _ran, later = composed(first, s3)
        assert edition_of(first, later)["sources"]["reading"] == [redo.name]
        ran, _shown = published(first, s3, "--allow-unrecorded")
        assert ran.code == 0, ran.stderr
        assert summary_in(s3, "reading")["run"] == redo.name
        mine = redone(second, READ, "20261219T000001Z", FEATURED)
        composed(second, s3)
        before = len(s3.requests)
        ran, _shown = published(second, s3, "--allow-unrecorded")
        assert ran.code == 1
        assert f"Reading of {DAY} in {POOL} is no longer the result {mine.name} started from; run this step again with --publish" in ran.stderr
        assert writes(s3.requests[before:]) == []


def test_a_run_with_code_that_was_not_committed_is_never_published(tmp_path):
    laid_out(tmp_path, settings=REMOTE)
    dirty = {"commit": COMMITTED["commit"], "dirty": True}
    with FakeS3() as s3:
        ran = compose(tmp_path, first_plan(), "--publish", variables=s3.variables(), code=lambda: dirty)
        assert (ran.code, ran.calls) == (1, [])
        assert "committed" in ran.stderr
        ran = compose(tmp_path, first_plan(), variables=s3.variables(), code=lambda: dirty)
        summary = json.loads(ran.stdout)
        ran, _shown = published(tmp_path, s3, "--allow-unrecorded", "--dry-run")
        assert ran.code == 1
        assert f"compose/{LABEL}/{summary['run']} ran with changes to the code that were not committed" in ran.stderr
        assert writes(s3.requests) == []


def test_publish_takes_the_latest_complete_result_of_each_stage_and_says_when_the_machine_holds_none(tmp_path):
    laid_out(tmp_path, settings=REMOTE)
    with FakeS3() as s3:
        ran, shown = published(tmp_path, s3, "--dry-run", "--allow-unrecorded")
        assert (ran.code, shown.get("results")) == (0, SAVED_RUNS), ran.stderr
        ran = ran_in(tmp_path, "publish", "2026-12-14", "--dry-run", variables=s3.variables())
        assert ran.code == 1
        assert "this machine holds no complete result of 2026-12-14" in ran.stderr


def test_a_run_with_publish_replaces_the_edition_and_takes_away_only_the_files_compose_made_that_it_no_longer_holds(tmp_path):
    laid_out(tmp_path, settings=REMOTE)
    with FakeS3() as s3:
        composed(tmp_path, s3)
        assert published(tmp_path, s3, "--allow-unrecorded")[0].code == 0
        stale, foreign = f"editions/{DAY}/2612.99999-gone.png", (f"editions/{DAY}/index.html", f"pages/{DAY}/index.html", f"editions/{DAY}/notes.txt")
        for key in (stale, *foreign):
            s3.put(POOL, key, b"held")
        _ran, again = composed(tmp_path, s3, "--publish")
        assert summary_in(s3, "compose")["run"] == again["run"]
        assert stale not in s3.keys(POOL)
        assert all(s3.objects[POOL, key] == b"held" for key in foreign)
        assert {step: summary_in(s3, step)["run"] for step in SAVED_RUNS} == SAVED_RUNS
        assert summary_in(s3, "compose")["base"] is not None


def test_a_day_published_once_goes_whole_to_a_bucket_that_does_not_hold_it_yet_and_reads_back_from_there(tmp_path):
    first, second = two_machines(tmp_path)
    with FakeS3() as s3:
        _ran, summary = composed(first, s3)
        assert published(first, s3, "--allow-unrecorded")[0].code == 0
    with FakeS3() as s3:
        assert published(first, s3, "--allow-unrecorded")[0].code == 0
        _ran, again = composed(second, s3, "--publish")
        assert edition_of(second, again)["papers"] == edition_of(first, summary)["papers"]
