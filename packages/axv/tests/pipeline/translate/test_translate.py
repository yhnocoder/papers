import io
import json
import sys
from pathlib import Path

from pipeline.curate.test_curate import CANDIDATE, CHOSEN, INTERESTED, KEPT, PROMOTED, UNSURE, WANTED, judged_through_main_text
from support import offline
from support.recalling import FIXTURES, Terminal, environment, recall, text

from axv.cli import main

SAVED = FIXTURES.parent / "translate" / "2611.34366v1"
SAVED_WORKDIR = "/Users/zach/.tongtu/papers/2611.34366v1"
STATUS = json.loads((SAVED / "status.json").read_text().replace(SAVED_WORKDIR, "WORKDIR"))
MANIFESTS = {path.name: json.loads(path.read_text()) for path in (SAVED / "build" / "manifests").glob("*.json")}
PDF_BYTES = b"%PDF-1.7 the Chinese translation"
SESSIONS_COST = round(MANIFESTS["translate.json"]["session"]["usage"]["cost_usd"] + MANIFESTS["precompile.json"]["fix_session"]["usage"]["cost_usd"], 6)
DAY = "2026-06-04"
FAKE_TONGTU = """#!{python}
import json, os, signal, sys, time
from pathlib import Path
here = Path(__file__).parent
argv = sys.argv[1:]
workdir = Path(argv[argv.index("--workdir") + 1])
with (here / "tongtu-calls.jsonl").open("a") as calls:
    calls.write(json.dumps({{"paper": workdir.name, "argv": argv}}) + "\\n")
held = workdir / "status.json"
if argv[0] == "status":
    print((held if held.exists() else here / "untouched.json").read_text().replace("WORKDIR", str(workdir)))
    sys.exit(0)
plan = json.loads((here / "tongtu-plan.json").read_text())
answer = plan[workdir.name].pop(0)
(here / "tongtu-plan.json").write_text(json.dumps(plan))
for name, content in answer["files"].items():
    (workdir / name).parent.mkdir(parents=True, exist_ok=True)
    (workdir / name).write_text(content)
held.write_text(json.dumps(answer["status"]))
sys.stderr.write(answer.get("stderr", ""))
if answer.get("interrupt"):
    os.kill(os.getppid(), signal.SIGINT)
    time.sleep(30)
sys.exit(answer.get("exit", 0))
"""


def status_of(changes, state, stage, **fields):
    stages = [each | changes.get(each["name"], {}) for each in STATUS["stages"]]
    return STATUS | {"state": state, "stage": stage, "stages": stages, **fields}


def absent(*names):
    return {name: {"status": "absent", "outputs_present": False, "manifest": None} for name in names}


UNTOUCHED = status_of(absent("fetch", "reconstruct", "precompile", "mask", "translate", "compile"), "interrupted", "fetch", pdf=None, pages=None, mode=None)
NOT_FETCHED_PAST = {"pdf": None, "pages": None, "translate_cost_usd": None, "translate_seconds": None}


def manifest_files(*names, **changed):
    return {f"build/manifests/{name}.json": json.dumps(MANIFESTS[f"{name}.json"] | changed.get(name, {})) for name in names}


def fetched_source():
    status = status_of(absent("precompile", "mask", "translate", "compile"), "interrupted", "precompile", **NOT_FETCHED_PAST)
    return {"files": manifest_files("fetch"), "status": status}


def fetched_pdf_only():
    reason = "no TeX source: src/ has no .tex files, only a PDF. The paper is rebuilt from its PDF."
    files = manifest_files("fetch", fetch={"kind": "pdf", "route": "pdf", "tex_files": [], "tex_chars": 0, "warnings": [reason]})
    status = status_of({"fetch": {"warnings": [reason]}} | absent("reconstruct", "precompile", "mask", "translate", "compile"), "interrupted", "reconstruct")
    return {"files": files, "status": status | NOT_FETCHED_PAST}


def translated():
    return {"files": manifest_files("fetch", "precompile", "mask", "translate", "compile") | {"out/2611.34366v1.zh.pdf": PDF_BYTES.decode()}, "status": STATUS}


def failed_to_compile():
    message = "after the fix session the translated PDF still fails the checks: undefined_references rose from 0 in the baseline to 3"
    files = manifest_files("fetch", "precompile", "mask", "translate", "compile", compile={"status": "compile_failed", "message": message})
    status = status_of({"compile": {"status": "compile_failed", "message": message}}, "failed", "compile", pdf=None, pages=None)
    return {"files": files, "status": status, "exit": 1}, message


def interrupted_after_precompile():
    status = status_of(absent("mask", "translate", "compile"), "interrupted", "mask", **NOT_FETCHED_PAST)
    return {"files": manifest_files("precompile"), "status": status, "interrupt": True}


def fake_tongtu(tmp_path, plan):
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir(exist_ok=True)
    fake = bin_folder / "tongtu"
    fake.write_text(FAKE_TONGTU.format(python=sys.executable))
    fake.chmod(0o755)
    (bin_folder / "untouched.json").write_text(json.dumps(UNTOUCHED))
    (bin_folder / "tongtu-plan.json").write_text(json.dumps(plan))
    (bin_folder / "tongtu-calls.jsonl").write_text("")


def tongtu_calls(tmp_path):
    return [json.loads(line) for line in (tmp_path / "bin" / "tongtu-calls.jsonl").read_text().splitlines()]


def curated(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    code, stdout, _stderr, _calls = recall(
        tmp_path, {"curate/review": [text([PROMOTED])], "curate/pick": [text([KEPT])]}, asked=[UNSURE, WANTED], command="curate"
    )
    assert code == 0
    return Path(json.loads(stdout)["result"])


def translate(tmp_path, plan, *arguments, stdout=None):
    fake_tongtu(tmp_path, plan)
    stdout, stderr = stdout or io.StringIO(), io.StringIO()
    code = main(["translate", *arguments, "--concurrency", "1"], environment(tmp_path, stdout, stderr))
    return code, stdout.getvalue(), stderr.getvalue(), tongtu_calls(tmp_path)


def rows_of(summary):
    return {row["id"]: row for row in map(json.loads, Path(summary["translate"]["translations"]).read_text().splitlines())}


def commands_of(calls):
    return [" ".join(call["argv"][:2]) if call["argv"][0] == "stage" else call["argv"][0] for call in calls if call["argv"][0] != "status"]


def test_only_the_featured_papers_are_translated_from_their_source_and_the_pdf_and_the_cost_of_every_session_are_kept(tmp_path):
    origin = curated(tmp_path)
    code, stdout, _stderr, calls = translate(tmp_path, {WANTED: [fetched_source(), translated()]}, DAY, "--from", str(origin))
    summary = json.loads(stdout)
    assert code == 0
    assert {call["paper"] for call in calls} == {WANTED}
    workdir = Path(summary["work"]) / "translate" / "chunks" / WANTED
    assert [call["argv"] for call in calls if call["argv"][0] != "status"] == [
        ["stage", "fetch", f"{WANTED}v1", "--workdir", str(workdir)],
        ["run", f"{WANTED}v1", "--workdir", str(workdir), "--agent-timeout", "3600"],
    ]
    row = rows_of(summary)[WANTED]
    assert (row["translated"], row["reason"], row["pages"]) == (True, None, STATUS["pages"])
    assert Path(row["pdf"]) == Path(summary["result"]) / "translate" / "pdf" / f"{WANTED}v1.zh.pdf"
    assert Path(row["pdf"]).read_bytes() == PDF_BYTES
    assert (row["usage"]["cost_usd"], summary["usage"]["cost_usd"]) == (SESSIONS_COST, SESSIONS_COST)
    assert summary["translate"]["statistics"]["counts"] == {"judged": 1, "translated": 1, "not_translated": 0}


def test_a_paper_that_arxiv_holds_only_as_a_pdf_is_not_translated_and_a_resumed_run_does_not_try_it_again(tmp_path):
    origin = curated(tmp_path)
    code, stdout, _stderr, calls = translate(tmp_path, {WANTED: [fetched_pdf_only()]}, DAY, "--from", str(origin), "--ids", WANTED)
    summary = json.loads(stdout)
    row = rows_of(summary)[WANTED]
    assert (code, commands_of(calls)) == (0, ["stage fetch"])
    assert (row["translated"], row["pdf"]) == (False, None)
    assert "only a PDF" in row["reason"]
    assert not (Path(summary["result"]) / "translate" / "pdf").exists()
    code, _stdout, stderr, calls = translate(tmp_path, {}, DAY, "--ids", WANTED, "--resume", summary["run"])
    assert (code, calls) == (0, [])
    assert f"not tried again: {WANTED}" in stderr


def test_a_paper_that_tongtu_fails_on_keeps_the_reason_tongtu_gave_and_what_its_sessions_cost(tmp_path):
    origin = curated(tmp_path)
    failed, message = failed_to_compile()
    code, stdout, _stderr, _calls = translate(tmp_path, {WANTED: [fetched_source(), failed]}, DAY, "--from", str(origin))
    summary = json.loads(stdout)
    row = rows_of(summary)[WANTED]
    assert (code, row["translated"], row["pdf"]) == (0, False, None)
    assert row["reason"] == f"tongtu compile ended as compile_failed: {message}"
    assert summary["usage"]["cost_usd"] == SESSIONS_COST


def test_an_interrupted_paper_goes_on_where_tongtu_stopped_and_its_sessions_are_counted_once(tmp_path):
    origin = curated(tmp_path)
    code, stdout, _stderr, calls = translate(tmp_path, {WANTED: [fetched_source(), interrupted_after_precompile()]}, DAY, "--from", str(origin))
    first = json.loads(stdout)
    assert (code, commands_of(calls), first["translate"]["complete"]) == (130, ["stage fetch", "run"], False)
    code, stdout, _stderr, calls = translate(tmp_path, {WANTED: [translated()]}, DAY, "--resume", first["run"])
    summary = json.loads(stdout)
    attempts = summary["translate"]["attempts"][WANTED]
    assert (code, commands_of(calls)) == (0, ["run"])
    assert [each["status"] for each in attempts] == ["interrupted", "translated"]
    assert sum(each["usage"].get("cost_usd", 0) for each in attempts) == SESSIONS_COST


def test_a_missing_tongtu_stops_the_run_without_taking_the_papers_for_failed_and_a_resume_goes_on_once_it_is_there(tmp_path):
    origin = curated(tmp_path)
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(["translate", DAY, "--from", str(origin)], environment(tmp_path, stdout, stderr))
    summary = json.loads(stdout.getvalue())
    assert (code, summary["translate"]["complete"], summary["translate"]["cannot_run"]["blocker"]) == (5, False, "cannot_start")
    assert "tongtu: it is not in PATH" in stderr.getvalue()
    code, _stdout, _stderr, calls = translate(tmp_path, {WANTED: [fetched_source(), translated()]}, DAY, "--resume", summary["run"])
    assert (code, commands_of(calls)) == (0, ["stage fetch", "run"])


def test_a_paper_curate_did_not_make_featured_is_refused_before_tongtu_starts(tmp_path):
    origin = curated(tmp_path)
    code, _stdout, stderr, calls = translate(tmp_path, {}, DAY, "--from", str(origin), "--ids", UNSURE)
    assert (code, calls) == (1, [])
    assert f"put these lower: {UNSURE} (Interested)" in stderr


def test_axv_status_shows_a_translate_run_and_its_summary_names_each_pdf_and_each_reason(tmp_path):
    origin = curated(tmp_path)
    _code, stdout, _stderr, _calls = translate(tmp_path, {WANTED: [fetched_pdf_only()]}, DAY, "--from", str(origin))
    name = f"translate/date-{DAY}/{json.loads(stdout)['run']}"
    shown = io.StringIO()
    assert main(["status"], offline.environment(tmp_path, tmp_path / "home", stdout=shown)) == 0
    assert json.loads(shown.getvalue()) == {"running": [], "last_ended": name}
    shown = Terminal()
    assert main(["status", name], offline.environment(tmp_path, tmp_path / "home", stdout=shown)) == 0
    drawn = " ".join(shown.getvalue().split())
    assert "0 translated, 1 not translated" in drawn
    assert "only a PDF" in drawn


def recorded_by_curate(origin, change):
    papers = origin / "curate" / "papers.jsonl"
    papers.write_text(text(change(row) for row in map(json.loads, papers.read_text().splitlines())))


def test_a_paper_is_translated_at_the_version_main_text_read_even_when_the_catalog_lists_a_later_one(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    code, stdout, _stderr, _calls = recall(
        tmp_path, {"curate/review": [text([PROMOTED])], "curate/pick": [text([CHOSEN])]}, asked=[UNSURE, WANTED], command="curate"
    )
    origin = Path(json.loads(stdout)["result"])
    recorded_by_curate(origin, lambda row: row | {"version": 1} if row["id"] == UNSURE else row)
    code, _stdout, _stderr, calls = translate(tmp_path, {UNSURE: [fetched_pdf_only()]}, DAY, "--from", str(origin), "--ids", UNSURE)
    assert code == 0
    assert [call["argv"][:3] for call in calls if call["argv"][0] == "stage"] == [["stage", "fetch", f"{UNSURE}v1"]]


def test_a_curate_run_that_did_not_record_the_version_main_text_read_is_refused_before_tongtu_starts(tmp_path):
    origin = curated(tmp_path)
    recorded_by_curate(origin, lambda row: {name: value for name, value in row.items() if name != "version"})
    code, _stdout, stderr, calls = translate(tmp_path, {}, DAY, "--from", str(origin))
    assert (code, calls) == (1, [])
    assert f"the Curate step of {origin} does not record which version of each paper it read" in stderr
