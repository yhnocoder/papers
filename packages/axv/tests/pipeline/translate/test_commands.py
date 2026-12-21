import json
from dataclasses import replace

from support.configs import written_config
from support.edits import rows_in, strings_edited
from support.programs import calls_of, faked
from support.recalling import FIXTURES, SETTINGS, ran_in, recall, text
from support.running import Terminal, run
from support.upstream import CANDIDATE, CHOSEN, DAY, INTERESTED, PROMOTED, UNSURE, WANTED, curated, judged_through_main_text

SAVED = FIXTURES.parent / "translate" / "2611.34366v1"
SAVED_WORKDIR = "/srv/tongtu/papers/2611.34366v1"
STATUS = strings_edited(json.loads((SAVED / "status.json").read_text()), SAVED_WORKDIR, "WORKDIR")
MANIFESTS = {path.name: json.loads(path.read_text()) for path in (SAVED / "build" / "manifests").glob("*.json")}
PDF_BYTES = b"%PDF-1.7 the Chinese translation"
SESSIONS_COST = round(MANIFESTS["translate.json"]["session"]["usage"]["cost_usd"] + MANIFESTS["precompile.json"]["fix_session"]["usage"]["cost_usd"], 6)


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
    faked(tmp_path / "bin", "tongtu", plan)
    (tmp_path / "bin" / "untouched.json").write_text(json.dumps(UNTOUCHED))


def translate(tmp_path, plan, *arguments):
    fake_tongtu(tmp_path, plan)
    ran = ran_in(tmp_path, "translate", *arguments, "--concurrency", "1")
    return replace(ran, calls=calls_of(tmp_path / "bin", "tongtu"))


def rows_of(tmp_path, summary):
    return {row["id"]: row for row in rows_in(tmp_path / summary["translate"]["translations"])}


def commands_of(calls):
    return [" ".join(call["argv"][:2]) if call["argv"][0] == "stage" else call["argv"][0] for call in calls if call["argv"][0] != "status"]


def test_only_the_featured_papers_are_translated_from_their_source_and_the_pdf_and_the_cost_of_every_session_are_kept(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {WANTED: [fetched_source(), translated()]}, DAY)
    summary = json.loads(ran.stdout)
    assert ran.code == 0
    assert {call["paper"] for call in ran.calls} == {WANTED}
    workdir = tmp_path / summary["work"] / "translate" / "chunks" / WANTED
    assert [call["argv"] for call in ran.calls if call["argv"][0] != "status"] == [
        ["stage", "fetch", f"{WANTED}v1", "--workdir", str(workdir)],
        ["run", f"{WANTED}v1", "--workdir", str(workdir), "--agent-timeout", "3600"],
    ]
    row = rows_of(tmp_path, summary)[WANTED]
    assert (row["translated"], row["reason"], row["pages"]) == (True, None, STATUS["pages"])
    pdf = tmp_path / summary["result"] / "translate" / "pdf" / f"{WANTED}v1.zh.pdf"
    assert pdf.read_bytes() == PDF_BYTES
    assert (row["usage"]["cost_usd"], summary["usage"]["cost_usd"]) == (SESSIONS_COST, SESSIONS_COST)
    assert summary["translate"]["statistics"]["counts"] == {"judged": 1, "translated": 1, "not_translated": 0}
    shown = run(["status", f"translate/date-{DAY}/{summary['run']}"], tmp_path, tmp_path / "home", stdout=Terminal())
    assert str(pdf) in "".join(shown.stdout.split())


def test_a_resumed_run_keeps_the_papers_it_was_started_with_and_needs_no_date(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {WANTED: [fetched_pdf_only()]}, DAY)
    full = f"translate/date-{DAY}/{json.loads(ran.stdout)['run']}"
    ran = translate(tmp_path, {}, "--resume", full)
    assert (ran.code, ran.calls) == (0, [])
    ran = translate(tmp_path, {}, DAY, UNSURE, "--resume", full)
    assert (ran.code, ran.calls) == (2, [])
    assert f"{full} works on the batch of {DAY}, not papers {UNSURE} of the batch of {DAY}" in ran.stderr


def test_a_paper_that_arxiv_holds_only_as_a_pdf_is_not_translated_and_a_resumed_run_does_not_try_it_again(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {WANTED: [fetched_pdf_only()]}, DAY, WANTED)
    summary = json.loads(ran.stdout)
    row = rows_of(tmp_path, summary)[WANTED]
    assert (ran.code, commands_of(ran.calls)) == (0, ["stage fetch"])
    assert row["translated"] is False
    assert "only a PDF" in row["reason"]
    assert not (tmp_path / summary["result"] / "translate" / "pdf").exists()
    ran = translate(tmp_path, {}, DAY, WANTED, "--resume", summary["run"])
    assert (ran.code, ran.calls) == (0, [])
    assert f"not tried again: {WANTED}" in ran.stderr


def test_a_paper_that_tongtu_fails_on_keeps_the_reason_tongtu_gave_and_what_its_sessions_cost(tmp_path):
    curated(tmp_path)
    failed, message = failed_to_compile()
    ran = translate(tmp_path, {WANTED: [fetched_source(), failed]}, DAY)
    summary = json.loads(ran.stdout)
    row = rows_of(tmp_path, summary)[WANTED]
    assert (ran.code, row["translated"]) == (0, False)
    assert not (tmp_path / summary["result"] / "translate" / "pdf").exists()
    assert row["reason"] == f"tongtu compile ended as compile_failed: {message}"
    assert summary["usage"]["cost_usd"] == SESSIONS_COST


def test_an_interrupted_paper_goes_on_where_tongtu_stopped_and_its_sessions_are_counted_once(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {WANTED: [fetched_source(), interrupted_after_precompile()]}, DAY)
    first = json.loads(ran.stdout)
    assert (ran.code, commands_of(ran.calls), first["translate"]["complete"]) == (1, ["stage fetch", "run"], False)
    ran = translate(tmp_path, {WANTED: [translated()]}, DAY, "--resume", first["run"])
    summary = json.loads(ran.stdout)
    attempts = summary["translate"]["attempts"][WANTED]
    assert (ran.code, commands_of(ran.calls)) == (0, ["run"])
    assert [each["status"] for each in attempts] == ["interrupted", "translated"]
    assert sum(each["usage"].get("cost_usd", 0) for each in attempts) == SESSIONS_COST


def test_a_missing_tongtu_stops_the_run_without_taking_the_papers_for_failed_and_a_resume_goes_on_once_it_is_there(tmp_path):
    curated(tmp_path)
    ran = ran_in(tmp_path, "translate", DAY)
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["translate"]["complete"], summary["translate"]["cannot_run"]["blocker"]) == (1, False, "cannot_start")
    assert "tongtu: it is not in PATH" in ran.stderr
    resumed = translate(tmp_path, {WANTED: [fetched_source(), translated()]}, DAY, "--resume", summary["run"])
    assert (resumed.code, commands_of(resumed.calls)) == (0, ["stage fetch", "run"])


def test_a_paper_curate_did_not_make_featured_is_refused_before_tongtu_starts(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {}, DAY, UNSURE)
    assert (ran.code, ran.calls) == (1, [])
    assert f"put these lower: {UNSURE} (Interested)" in ran.stderr


def test_axv_status_shows_a_translate_run_and_its_summary_names_each_pdf_and_each_reason(tmp_path):
    curated(tmp_path)
    ran = translate(tmp_path, {WANTED: [fetched_pdf_only()]}, DAY)
    name = f"translate/date-{DAY}/{json.loads(ran.stdout)['run']}"
    listed = run(["status"], tmp_path, tmp_path / "home")
    assert listed.code == 0
    assert json.loads(listed.stdout) == {"running": [], "last_ended": name}
    shown = run(["status", name], tmp_path, tmp_path / "home", stdout=Terminal())
    assert shown.code == 0
    drawn = " ".join(shown.stdout.split())
    assert "0 translated, 1 not translated" in drawn
    assert "only a PDF" in drawn


def recorded_by_curate(origin, change):
    papers = origin / "curate" / "papers.jsonl"
    papers.write_text(text(change(row) for row in rows_in(papers)))


def test_a_paper_is_translated_at_the_version_main_text_read_even_when_the_catalog_lists_a_later_one(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    ran = recall(tmp_path, {"curate/review": [text([PROMOTED])], "curate/pick": [text([CHOSEN])]}, asked=[DAY], command="curate")
    origin = tmp_path / json.loads(ran.stdout)["result"]
    recorded_by_curate(origin, lambda row: row | {"version": 1} if row["id"] == UNSURE else row)
    ran = translate(tmp_path, {UNSURE: [fetched_pdf_only()]}, DAY, UNSURE)
    assert ran.code == 0
    assert [call["argv"][:3] for call in ran.calls if call["argv"][0] == "stage"] == [["stage", "fetch", f"{UNSURE}v1"]]


def test_a_curate_run_that_did_not_record_the_version_main_text_read_is_refused_before_tongtu_starts(tmp_path):
    origin = curated(tmp_path)
    recorded_by_curate(origin, lambda row: {name: value for name, value in row.items() if name != "version"})
    ran = translate(tmp_path, {}, DAY)
    assert (ran.code, ran.calls) == (1, [])
    assert f"the Curate step of {origin} does not record which version of each paper it read" in ran.stderr


def test_a_paper_outside_any_day_is_translated_at_the_latest_version_the_catalog_holds(tmp_path):
    written_config(tmp_path / "axv.toml", SETTINGS)
    ran = translate(tmp_path, {UNSURE: [fetched_pdf_only()]}, UNSURE)
    summary = json.loads(ran.stdout)
    assert (ran.code, (tmp_path / summary["result"]).parent.name.startswith("papers-")) == (0, True)
    assert [call["argv"][:3] for call in ran.calls if call["argv"][0] == "stage"] == [["stage", "fetch", f"{UNSURE}v2"]]
