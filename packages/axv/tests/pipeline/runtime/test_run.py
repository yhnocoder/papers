import fcntl
import io
import json
import re
import shutil

import pytest
from support.recalling import (
    AGENT_LOGS,
    BROKEN_FIRST,
    CONFIG,
    FIXTURES,
    GOOD_FIRST,
    GOOD_SECOND,
    IDS,
    LABEL,
    LIMIT,
    REJECTED,
    RUN,
    UNKNOWN_MODEL,
    Terminal,
    environment,
    fake_agentrun,
    judged_ids,
    recall,
    result_of,
    rows,
    text,
)

from axv.cli import main


def test_a_chunk_that_fails_the_check_is_judged_again_and_the_run_is_summed_up(tmp_path):
    code, stdout, _stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, GOOD_FIRST], "02": [GOOD_SECOND]})
    whole = json.loads(stdout)
    summary = whole["abstract"]
    assert code == 0
    assert stdout.count("\n") == 1
    assert [call["chunk"] for call in calls] == ["01", "01", "02"]
    assert [len(tried) for tried in summary["attempts"].values()] == [2, 1]
    assert summary["attempts"]["01"][0]["problems"][0].startswith("第 1 行（2606.04031）")
    assert summary["judged_by_attempt"] == {"01": 2, "02": 1}
    assert summary["complete"] is True
    assert summary["statistics"]["counts"]["by_interest"] == {"want": 2, "unsure": 2, "cannot_judge": 0, "no": 8}
    assert judged_ids(result_of(tmp_path)) == [row["id"] for row in rows()]
    assert json.loads((result_of(tmp_path) / "summary.json").read_text()) == whole
    assert json.loads((result_of(tmp_path) / "abstract" / "summary.json").read_text()).items() <= summary.items()


def test_a_chunk_that_fails_twice_is_given_up_while_the_others_finish_and_their_judgments_are_written(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)["abstract"]
    assert code == 3
    assert [call["chunk"] for call in calls] == ["01", "01", "02"]
    assert summary["states"] == {"01": "failed", "02": "passed"}
    assert summary["complete"] is False
    assert summary["unjudged_papers"] == [row["id"] for row in rows()[:6]]
    assert judged_ids(result_of(tmp_path)) == [row["id"] for row in rows()[6:]]
    assert "01 failed 2 attempts" in stderr
    assert "--resume 20261214T093000Z" in stderr


def test_an_agentrun_that_fails_without_output_counts_as_an_attempt_and_its_reason_is_kept_on_one_line(tmp_path):
    crash = {"exit": 1, "stderr": "Traceback (most recent call last):\n  boom\n"}
    code, stdout, _stderr, calls = recall(tmp_path, {"01": [crash, crash], "02": [GOOD_SECOND]})
    last = json.loads(stdout)["abstract"]["attempts"]["01"][-1]
    assert (code, [call["chunk"] for call in calls]) == (3, ["01", "01", "02"])
    assert (last["status"], last["detail"], last["problems"]) == ("failed", "Traceback (most recent call last): boom", ["还没有 judged.jsonl"])


def test_a_resumed_run_judges_only_the_chunks_that_have_not_passed_and_keeps_every_attempt(tmp_path):
    code, _stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    assert code == 3
    code, stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(stdout)["abstract"]
    assert code == 0
    assert [call["chunk"] for call in calls] == ["02"]
    assert [(each["number"], each["invocation"], each["passed"]) for each in summary["attempts"]["02"]] == [(1, 1, False), (2, 1, False), (3, 2, True)]
    assert summary["judged_by_attempt"] == {"01": 1, "02": 3}
    assert (summary["resumed"], [each["ended"] for each in summary["invocations"]]) == (1, ["unfinished", "finished"])
    assert summary["statistics"]["counts"]["judged"] == 12


def test_a_finder_file_among_the_chunks_is_not_taken_for_a_chunk_when_the_run_is_resumed(tmp_path):
    code, _stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    assert code == 3
    chunks = tmp_path / "recall" / "work" / RUN / "abstract" / "chunks"
    shutil.copyfile(FIXTURES.parent / "runtime" / "status" / "finder.DS_Store", chunks / ".DS_Store")
    code, stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert (code, [call["chunk"] for call in calls]) == (0, ["02"])
    assert json.loads(stdout)["abstract"]["judged_by_attempt"] == {"01": 1, "02": 3}


def test_a_run_is_resumed_by_the_full_name_it_was_started_under(tmp_path):
    _code, _stdout, stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    started = stderr.split("Started run ", 1)[1].split(";", 1)[0]
    code, _stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", started)
    assert (started.count("/"), code, [call["chunk"] for call in calls]) == (2, 0, ["02"])


def test_a_resumed_run_keeps_its_model(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    stderr = io.StringIO()
    assert main(["recall", "abstract", *IDS, "--resume", "20261214T093000Z", "--model", "opus"], environment(tmp_path, stderr=stderr)) == 1
    assert "was started with model sonnet" in stderr.getvalue()


def test_a_resumed_run_keeps_its_taste_and_check_when_the_config_and_the_package_change(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    (tmp_path / "axv.toml").write_text(CONFIG.replace("[recall.abstract]", '[recall]\ntaste = "gone.md"\n\n[recall.abstract]'))
    kept = result_of(tmp_path) / "abstract" / "skill" / "abstract" / "check.py"
    kept.write_text(
        kept.read_text().replace(
            'if __name__ == "__main__":\n', 'if __name__ == "__main__":\n    import sys\n    if sys.argv[-1].endswith("02"):\n        sys.exit("kept check")\n'
        )
    )
    code, stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND, GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(stdout)["abstract"]
    assert code == 3
    assert summary["attempts"]["02"][-1]["problems"] == ["kept check"]
    assert len(calls) == 2


def test_each_agent_works_in_its_own_folder_with_the_skill_and_without_the_expectations(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out  # 优化理论\n")
    _code, _stdout, _stderr, calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--extra", "只看标题", "--expect", "cases.txt")
    argv = calls[0]["argv"]
    work = tmp_path / "recall" / "work" / RUN
    assert argv[argv.index("--cwd") + 1] == str(work / "abstract" / "chunks" / "01")
    assert "只看标题" in argv[argv.index("--prompt") + 1]
    assert "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1" in argv
    assert "--no-subagents" in argv
    skill = {f".skills/recall/{name}" for name in ("SKILL.md", "taste.md", "instructions.md", "schema.py", "taste.py", "checking.py", "check.py")}
    assert skill | {"papers.jsonl", "pages/01.md"} <= set(calls[0]["files"])
    assert "优化理论" not in "".join(path.read_text() for path in work.rglob("*") if path.is_file() and path.suffix in {".md", ".jsonl", ".json"})
    kept = ["attempts.jsonl", "chunks.json", "invocations.json", "judgments.jsonl", "logs", "papers.jsonl", "skill", "summary.json"]
    assert sorted(path.name for path in result_of(tmp_path).iterdir()) == ["abstract", "run.json", "summary.json"]
    assert sorted(path.name for path in (result_of(tmp_path) / "abstract").iterdir()) == kept
    assert sorted(path.name for path in work.iterdir()) == ["abstract", "lock"]
    assert sorted(path.name for path in (work / "abstract").iterdir()) == ["chunks", "logs", "sessions"]


def test_the_usage_limit_stops_new_sessions_and_is_not_taken_for_a_failed_check(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, LIMIT], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)["abstract"]
    assert code == 4
    assert [call["chunk"] for call in calls] == ["01", "01"]
    assert summary["states"] == {"01": "limit", "02": "not_started"}
    assert summary["unjudged_papers"] == [row["id"] for row in rows()]
    assert stderr.count("no more sessions start") == 1


def test_a_run_stopped_by_the_usage_limit_goes_on_when_resumed(tmp_path):
    recall(tmp_path, {"01": [LIMIT], "02": [GOOD_SECOND]})
    code, stdout, _stderr, calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert code == 0
    assert [call["chunk"] for call in calls] == ["01", "02"]
    assert json.loads(stdout)["abstract"]["statistics"]["counts"]["judged"] == 12


def test_a_sandbox_that_cannot_start_stops_every_chunk_at_once_and_says_what_to_fix(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [REJECTED, REJECTED], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)["abstract"]
    assert code == 5
    assert len(calls) == 1
    assert summary["states"] == {"01": "cannot_run", "02": "not_started"}
    assert summary["cannot_run"]["blocker"] == "rejected"
    assert "Fix what its message names, then go on with --resume 20261214T093000Z" in stderr


def test_an_unknown_model_stops_every_chunk_at_once_and_does_not_offer_a_resume_that_keeps_it(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [UNKNOWN_MODEL, UNKNOWN_MODEL], "02": [GOOD_SECOND]})
    assert (code, len(calls)) == (5, 1)
    assert json.loads(stdout)["abstract"]["cannot_run"]["blocker"] == "unknown_model"
    assert "start a new run with another --model" in stderr
    assert "--resume" not in stderr


def without_execute(fake):
    fake.chmod(0o644)


def without_shebang(fake):
    fake.write_text("\n" + fake.read_text())


@pytest.mark.parametrize(
    ("broken", "reason"),
    [
        (lambda fake: fake.unlink(), "cannot start agentrun: it is not in PATH"),
        (without_execute, "it is not executable ([Errno 13] Permission denied)"),
        (without_shebang, "it is not a program this machine can run"),
    ],
)
def test_an_agentrun_that_cannot_be_started_stops_the_run_at_once_and_a_resume_goes_on_once_it_is_fixed(tmp_path, broken, reason):
    broken(fake_agentrun(tmp_path, {}))
    code, stdout, stderr, calls = recall(tmp_path, None)
    summary = json.loads(stdout)["abstract"]
    assert (code, calls) == (5, [])
    assert summary["states"] == {"01": "cannot_run", "02": "not_started"}
    assert summary["cannot_run"]["blocker"] == "cannot_start"
    assert reason in summary["cannot_run"]["detail"]
    assert "then go on with --resume 20261214T093000Z" in stderr
    code, stdout, _stderr, calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(stdout)["abstract"]
    assert (code, [call["chunk"] for call in calls]) == (0, ["01", "02"])
    assert [(each["number"], each["status"]) for each in summary["attempts"]["01"]] == [(1, "cannot_start"), (2, "finished")]


def test_the_tokens_and_cost_of_each_session_are_summed(tmp_path):
    first, second = (json.loads(line) for line in (AGENT_LOGS / "end-events.jsonl").read_text().splitlines())
    _code, stdout, _stderr, _calls = recall(tmp_path, {"01": [{"judged": GOOD_FIRST, "end": first}], "02": [{"judged": GOOD_SECOND, "end": second}]})
    summary = json.loads(stdout)
    assert summary["abstract"]["usage_by_chunk"]["01"]["output_tokens"] == first["usage"]["output_tokens"]
    assert summary["usage"]["cost_usd"] == round(first["usage"]["cost_usd"] + second["usage"]["cost_usd"], 6)
    assert summary["usage"]["cache_read_tokens"] == first["usage"]["cache_read_tokens"] + second["usage"]["cache_read_tokens"]


def test_each_attempt_names_the_session_that_agentrun_kept_in_the_work_folder(tmp_path):
    end = json.loads((AGENT_LOGS / "session-end.jsonl").read_text())
    _code, stdout, _stderr, calls = recall(tmp_path, {"01": [{"judged": GOOD_FIRST, "end": end}], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)["abstract"]
    argv = calls[0]["argv"]
    sessions = tmp_path / "recall" / "work" / RUN / "abstract" / "sessions"
    assert argv[argv.index("--session-dir") + 1] == summary["sessions"] == str(sessions)
    assert [each["session"] for each in summary["attempts"]["01"]] == [end["session_id"]]


def test_two_runs_started_in_the_same_second_get_their_own_names(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    code, stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    assert (code, json.loads(stdout)["run"]) == (0, "20261214T093000Z-2")


def test_a_run_that_another_axv_is_judging_is_not_judged_twice(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    with (tmp_path / "recall" / "work" / RUN / "lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        code, _stdout, stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert (code, calls) == (1, [])
    assert "is judging run 20261214T093000Z" in stderr


def test_on_a_terminal_the_result_is_a_summary_for_people_that_names_what_is_missing(tmp_path):
    unclear = rows()[6] | {"interest": "cannot_judge", "reason": "unclear", "question": None, "why": "摘要没说清贡献。"}
    recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [text([unclear, *rows()[7:]])]})
    fake_agentrun(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST]})
    stdout = Terminal()
    main(["recall", "abstract", *IDS, "--resume", "20261214T093000Z"], environment(tmp_path, stdout=stdout))
    shown = stdout.getvalue()
    title = json.loads((result_of(tmp_path) / "abstract" / "papers.jsonl").read_text().splitlines()[6])["title"]
    assert not shown.lstrip().startswith("{")
    assert "Judged 6 of 12 papers, so the step is incomplete" in shown
    assert unclear["id"] in shown
    assert title[:30] in shown
    assert "01" in shown.split("Unfinished chunks")[1]


def test_a_run_of_a_day_leaves_out_the_withdrawn_papers_and_says_which(tmp_path):
    code, stdout, stderr, _calls = recall(tmp_path, {"01": [REJECTED]}, asked=["2026-06-04"])
    summary = json.loads(stdout)
    run = tmp_path / "recall" / "runs" / "date-2026-06-04" / "20261214T093000Z"
    assert code == 5
    assert [paper["id"] for paper in summary["withdrawn"]] == ["2606.05633"]
    assert summary["papers"] == 28
    assert "2606.05633" not in (run / "abstract" / "papers.jsonl").read_text()
    assert "Left out 1 withdrawn paper: 2606.05633" in stderr


def test_the_judgments_are_compared_with_the_expectations_and_the_ones_that_differ_come_with_their_reasons(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out  # 应当判为不想看\nhttps://arxiv.org/abs/2606.03381 in\n")
    _code, stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--expect", "cases.txt")
    compared = json.loads(stdout)["expectations"]
    [missed] = compared["not_as_expected"]
    assert (compared["papers"], compared["as_expected"], compared["unjudged"]) == (3, 2, [])
    assert (missed["id"], missed["expected"], missed["judged"], missed["why"]) == (
        "2606.03770",
        "out",
        " · ".join(["want", *rows()[1]["directions"]]),
        rows()[1]["why"],
    )
    assert missed["title"].startswith("E2LLM")


def test_on_a_terminal_the_papers_not_as_expected_are_listed_with_the_reason_of_the_agent(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    fake_agentrun(tmp_path, {"02": [BROKEN_FIRST, BROKEN_FIRST]})
    stdout = Terminal()
    main(["recall", "abstract", *IDS, "--resume", "20261214T093000Z", "--expect", "cases.txt"], environment(tmp_path, stdout=stdout))
    shown = "".join(re.sub(r"\x1b\[[0-9;]*m", "", stdout.getvalue()).split())
    assert "1of2asexpected" in shown
    assert "2606.03770" in shown
    assert "".join(rows()[1]["why"].split()) in shown


def test_one_file_can_name_the_papers_and_hold_their_expectations(tmp_path):
    lines = [f"{paper} {'in' if number % 2 else 'out'}" for number, paper in enumerate(IDS)]
    (tmp_path / "cases.txt").write_text("# 12 篇\n" + "\n".join(lines) + "\n")
    code, stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--expect", "cases.txt", asked=["cases.txt"])
    summary = json.loads(stdout)
    assert (code, summary["run"], summary["ids"]) == (0, "20261214T093000Z", IDS)
    assert summary["expectations"]["papers"] == 12


def test_expectations_of_papers_the_run_does_not_judge_are_refused_before_any_run_is_made(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.05633 out\n")
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--expect", "cases.txt")
    assert (code, calls) == (1, [])
    assert "expects papers this run does not judge: 2606.05633" in stderr
    assert not (tmp_path / "recall").exists()


def test_each_command_refuses_expectations_that_only_a_step_it_does_not_run_can_meet_before_any_run_is_made(tmp_path):
    for command, wanted in (("abstract", "related+"), ("abstract", "related"), ("main-text", "featured"), ("main-text", "featured+")):
        (tmp_path / "cases.txt").write_text(f"2606.04031 out\n2606.03770 {wanted}\n")
        code, _stdout, stderr, calls = recall(tmp_path, {}, "--expect", "cases.txt", command=command)
        assert (code, calls) == (1, [])
        assert f"cases.txt line 2: {wanted} is decided by a step this command does not run" in stderr
    (tmp_path / "cases.txt").write_text("2606.04031 out+\n")
    code, _stdout, stderr, _calls = recall(tmp_path, {}, "--expect", "cases.txt", command="main-text")
    assert code == 1
    assert "cases.txt line 1: write a paper, then interested, related or out, or interested+ or related+" in stderr
    assert not (tmp_path / "recall").exists()


def test_papers_that_cannot_be_judged_are_refused_before_any_run_is_made(tmp_path):
    expected = {
        ("2026-06-04", "2606.04031"): (2, "either one DATE"),
        ("2026-06-04", "2026-06-05"): (2, "name one DATE, not 2"),
        ("2606.04031", "2606.99999", "2607.00001v2"): (1, "does not hold 2606.99999, 2607.00001"),
        ("arxiv.org/abs/2606.04031",): (2, "no file of that name exists either"),
    }
    for asked, (exit_code, message) in expected.items():
        code, _stdout, stderr, calls = recall(tmp_path, {}, asked=asked)
        assert (code, calls) == (exit_code, [])
        assert message in stderr
    assert not (tmp_path / "recall").exists()


def test_the_taste_and_instructions_named_on_the_command_line_are_the_ones_the_agents_read_and_a_resumed_run_keeps_its_own(tmp_path):
    skills = FIXTURES.parents[3] / "src" / "axv" / "skills"
    taste, instructions = tmp_path / "taste.md", tmp_path / "abstract.md"
    taste.write_text((skills / "recall" / "taste.md").read_text() + "\n只看标题。\n")
    instructions.write_text((skills / "recall" / "abstract" / "instructions.md").read_text() + "\n只看摘要。\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]}, "--taste", "taste.md", "--instructions", "abstract.md")
    chunk = tmp_path / "recall" / "work" / RUN / "abstract" / "chunks" / "01"
    assert (chunk / ".skills" / "recall" / "taste.md").read_text() == taste.read_text()
    assert (chunk / ".skills" / "recall" / "instructions.md").read_text() == instructions.read_text()
    described = json.loads((result_of(tmp_path) / "run.json").read_text())
    assert (described["taste"], described["abstract"]["instructions"]) == (str(taste), str(instructions))
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--resume", "20261214T093000Z", "--instructions", "other.md")
    assert (code, calls) == (1, [])
    assert "a resumed run keeps it, so leave the option out" in stderr


def test_instructions_whose_example_breaks_the_schema_are_refused_before_any_agent_starts(tmp_path):
    instructions = (FIXTURES.parents[3] / "src" / "axv" / "skills" / "recall" / "abstract" / "instructions.md").read_text()
    (tmp_path / "abstract.md").write_text(instructions.replace('"interest": "want"', '"interest": "maybe"', 1))
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--instructions", "abstract.md")
    assert (code, calls) == (1, [])
    assert "abstract.md 的示例 0000.00001 不合格" in stderr
    assert list((tmp_path / "recall" / "runs" / LABEL).iterdir()) == []


def test_ctrl_c_while_the_run_is_made_leaves_no_half_made_run_and_no_traceback(tmp_path, monkeypatch):
    def interrupted(*_arguments):
        raise KeyboardInterrupt

    monkeypatch.setattr("axv.pipeline.recall.abstract.write_pages", interrupted)
    code, stdout, stderr, calls = recall(tmp_path, {})
    assert (code, stdout, stderr.splitlines()[1:], calls) == (130, "", ["axv: interrupted"], [])
    assert list((tmp_path / "recall" / "runs" / LABEL).iterdir()) == []
    assert list((tmp_path / "recall" / "work" / LABEL).iterdir()) == []


@pytest.mark.parametrize(
    ("answer", "blocker"),
    [(REJECTED, "rejected"), (UNKNOWN_MODEL, "unknown model")],
)
def test_on_a_terminal_a_run_the_agents_cannot_run_shows_why_and_what_to_do(tmp_path, answer, blocker):
    _code, stdout, _stderr, _calls = recall(tmp_path, {"01": [answer, answer], "02": [GOOD_SECOND]})
    cannot = json.loads(stdout)["abstract"]["cannot_run"]
    shown = Terminal()
    main(["status", RUN], environment(tmp_path, stdout=shown))
    flat = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", shown.getvalue()).split())
    assert f"The agents cannot run ({blocker}): {' '.join(cannot['detail'].split())}" in flat
    assert " ".join(cannot["fix"].split()) in flat
