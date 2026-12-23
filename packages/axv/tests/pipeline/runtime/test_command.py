import fcntl
import json
import re
import shutil

import pytest
from support.configs import merged, written_config
from support.edits import edited, rows_in
from support.programs import FAKES
from support.recalling import (
    AGENT_LOGS,
    BROKEN_FIRST,
    FIXTURES,
    GOOD_FIRST,
    GOOD_SECOND,
    IDS,
    LABEL,
    LIMIT,
    REJECTED,
    RUN,
    SETTINGS,
    UNKNOWN_MODEL,
    fake_agentrun,
    judged_ids,
    ran_in,
    recall,
    result_of,
    rows,
    text,
)
from support.running import Terminal, plain, run

from axv.pipeline.flow import FLOW


def test_a_chunk_that_fails_the_check_is_judged_again_and_the_run_is_summed_up(tmp_path):
    ran = recall(tmp_path, {"01": [BROKEN_FIRST, GOOD_FIRST], "02": [GOOD_SECOND]})
    whole = json.loads(ran.stdout)
    summary = whole["abstract"]
    assert ran.code == 0
    assert ran.stdout.count("\n") == 1
    assert [call["chunk"] for call in ran.calls] == ["01", "01", "02"]
    assert [len(tried) for tried in summary["attempts"].values()] == [2, 1]
    assert "2606.04031" in summary["attempts"]["01"][0]["problems"][0]
    assert summary["judged_by_attempt"] == {"01": 2, "02": 1}
    assert summary["complete"] is True
    assert summary["statistics"]["counts"]["by_interest"] == {"beyond": 1, "related": 1, "cannot_judge": 0, "no": 10}
    assert judged_ids(result_of(tmp_path)) == [row["id"] for row in rows()]
    assert json.loads((result_of(tmp_path) / "summary.json").read_text()) == whole
    assert json.loads((result_of(tmp_path) / "abstract" / "summary.json").read_text()).items() <= summary.items()


def test_a_chunk_that_fails_twice_is_given_up_while_the_others_finish_and_their_judgments_are_written(tmp_path):
    ran = recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [GOOD_SECOND]})
    summary = json.loads(ran.stdout)["abstract"]
    assert ran.code == 3
    assert [call["chunk"] for call in ran.calls] == ["01", "01", "02"]
    assert summary["states"] == {"01": "failed", "02": "passed"}
    assert summary["complete"] is False
    assert summary["unjudged_papers"] == [row["id"] for row in rows()[:6]]
    assert judged_ids(result_of(tmp_path)) == [row["id"] for row in rows()[6:]]
    assert "01 failed 2 attempts" in ran.stderr
    assert f"axv recall --resume recall/{RUN}\n" in ran.stderr


def test_an_agentrun_that_fails_without_output_counts_as_an_attempt_and_its_reason_is_kept_on_one_line(tmp_path):
    crash = {"exit": 1, "stderr": "Traceback (most recent call last):\n  boom\n"}
    ran = recall(tmp_path, {"01": [crash, crash], "02": [GOOD_SECOND]})
    last = json.loads(ran.stdout)["abstract"]["attempts"]["01"][-1]
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (3, ["01", "01", "02"])
    assert (last["status"], last["detail"], last["problems"]) == ("failed", "Traceback (most recent call last): boom", ["还没有 judged.jsonl"])


def test_a_resumed_run_judges_only_the_chunks_that_have_not_passed_and_keeps_every_attempt(tmp_path):
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    assert ran.code == 3
    ran = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(ran.stdout)["abstract"]
    assert ran.code == 0
    assert [call["chunk"] for call in ran.calls] == ["02"]
    assert [(each["number"], each["invocation"], each["passed"]) for each in summary["attempts"]["02"]] == [(1, 1, False), (2, 1, False), (3, 2, True)]
    assert summary["judged_by_attempt"] == {"01": 1, "02": 3}
    assert (summary["resumed"], [each["ended"] for each in summary["invocations"]]) == (1, ["unfinished", "finished"])
    assert summary["statistics"]["counts"]["judged"] == 12


def test_a_finder_file_among_the_chunks_is_not_taken_for_a_chunk_when_the_run_is_resumed(tmp_path):
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    assert ran.code == 3
    chunks = tmp_path / "recall" / "work" / RUN / "abstract" / "chunks"
    shutil.copyfile(FIXTURES.parent / "runtime" / "status" / "finder.DS_Store", chunks / ".DS_Store")
    ran = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["02"])
    assert json.loads(ran.stdout)["abstract"]["judged_by_attempt"] == {"01": 1, "02": 3}


def test_a_run_is_resumed_by_the_full_name_it_was_started_under(tmp_path):
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    started = ran.stderr.split("Started run ", 1)[1].split(";", 1)[0]
    ran = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", started)
    assert (started.count("/"), ran.code, [call["chunk"] for call in ran.calls]) == (2, 0, ["02"])


def test_a_resumed_run_keeps_its_model(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    ran = ran_in(tmp_path, "recall", "--step", "abstract", *IDS, "--resume", "20261214T093000Z", "--model", "opus")
    assert ran.code == 1
    assert "was started with model sonnet" in ran.stderr


def test_a_resumed_run_keeps_its_taste_and_check_when_the_config_and_the_package_change(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    written_config(tmp_path / "axv.toml", merged(SETTINGS, {"recall": {"taste": "gone.md"}}))
    shutil.copyfile(FAKES / "check_refusing_chunk_02.py", result_of(tmp_path) / "abstract" / "skill" / "abstract" / "check.py")
    ran = recall(tmp_path, {"02": [GOOD_SECOND, GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(ran.stdout)["abstract"]
    assert ran.code == 3
    assert summary["attempts"]["02"][-1]["problems"] == ["kept check"]
    assert len(ran.calls) == 2


def test_each_agent_works_in_its_own_folder_with_the_skill_and_without_the_expectations(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out  # 优化理论\n")
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--extra", "只看标题", "--expect", "cases.txt")
    argv = ran.calls[0]["argv"]
    work = tmp_path / "recall" / "work" / RUN
    assert argv[argv.index("--cwd") + 1] == str(work / "abstract" / "chunks" / "01")
    assert "只看标题" in argv[argv.index("--prompt") + 1]
    assert "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1" in argv
    assert "--no-subagents" in argv
    skill = {f".skills/recall/{name}" for name in ("SKILL.md", "taste.md", "instructions.md", "schema.py", "taste.py", "checking.py", "check.py")}
    assert skill | {"papers.jsonl", "pages/01.md"} <= set(ran.calls[0]["files"])
    assert "优化理论" not in "".join(path.read_text() for path in work.rglob("*") if path.is_file() and path.suffix in {".md", ".jsonl", ".json"})
    kept = ["attempts.jsonl", "chunks.json", "inputs.jsonl", "invocations.json", "judgments.jsonl", "logs", "papers.jsonl", "skill", "summary.json"]
    assert sorted(path.name for path in result_of(tmp_path).iterdir()) == ["abstract", "run.json", "summary.json"]
    assert sorted(path.name for path in (result_of(tmp_path) / "abstract").iterdir()) == kept
    assert sorted(path.name for path in work.iterdir()) == ["abstract", "lock"]
    assert sorted(path.name for path in (work / "abstract").iterdir()) == ["chunks", "logs", "sessions"]


def test_the_usage_limit_stops_new_sessions_and_is_not_taken_for_a_failed_check(tmp_path):
    ran = recall(tmp_path, {"01": [BROKEN_FIRST, LIMIT], "02": [GOOD_SECOND]})
    summary = json.loads(ran.stdout)["abstract"]
    assert ran.code == 4
    assert [call["chunk"] for call in ran.calls] == ["01", "01"]
    assert summary["states"] == {"01": "limit", "02": "not_started"}
    assert summary["unjudged_papers"] == [row["id"] for row in rows()]
    assert ran.stderr.count("no more sessions start") == 1


def test_a_run_stopped_by_the_usage_limit_goes_on_when_resumed(tmp_path):
    recall(tmp_path, {"01": [LIMIT], "02": [GOOD_SECOND]})
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert ran.code == 0
    assert [call["chunk"] for call in ran.calls] == ["01", "02"]
    assert json.loads(ran.stdout)["abstract"]["statistics"]["counts"]["judged"] == 12


def test_a_sandbox_that_cannot_start_stops_every_chunk_at_once_and_says_what_to_fix(tmp_path):
    ran = recall(tmp_path, {"01": [REJECTED, REJECTED], "02": [GOOD_SECOND]})
    summary = json.loads(ran.stdout)["abstract"]
    assert ran.code == 1
    assert len(ran.calls) == 1
    assert summary["states"] == {"01": "cannot_run", "02": "not_started"}
    assert summary["cannot_run"]["blocker"] == "rejected"
    assert f"Fix what its message names, then go on with axv recall --resume recall/{RUN}" in ran.stderr


def test_an_unknown_model_stops_every_chunk_at_once_and_does_not_offer_a_resume_that_keeps_it(tmp_path):
    ran = recall(tmp_path, {"01": [UNKNOWN_MODEL, UNKNOWN_MODEL], "02": [GOOD_SECOND]})
    assert (ran.code, len(ran.calls)) == (1, 1)
    assert json.loads(ran.stdout)["abstract"]["cannot_run"]["blocker"] == "unknown_model"
    assert "start a new run with another --model" in ran.stderr
    assert "--resume" not in ran.stderr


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
    ran = recall(tmp_path, None)
    summary = json.loads(ran.stdout)["abstract"]
    assert (ran.code, ran.calls) == (1, [])
    assert summary["states"] == {"01": "cannot_run", "02": "not_started"}
    assert summary["cannot_run"]["blocker"] == "cannot_start"
    assert reason in summary["cannot_run"]["detail"]
    assert f"then go on with axv recall --resume recall/{RUN}" in ran.stderr
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(ran.stdout)["abstract"]
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["01", "02"])
    assert [(each["number"], each["status"]) for each in summary["attempts"]["01"]] == [(1, "cannot_start"), (2, "finished")]


def test_the_tokens_and_cost_of_each_session_are_summed(tmp_path):
    first, second = rows_in(AGENT_LOGS / "end-events.jsonl")
    ran = recall(tmp_path, {"01": [{"judged": GOOD_FIRST, "end": first}], "02": [{"judged": GOOD_SECOND, "end": second}]})
    summary = json.loads(ran.stdout)
    assert summary["abstract"]["usage_by_chunk"]["01"]["output_tokens"] == first["usage"]["output_tokens"]
    assert summary["usage"]["cost_usd"] == round(first["usage"]["cost_usd"] + second["usage"]["cost_usd"], 6)
    assert summary["usage"]["cache_read_tokens"] == first["usage"]["cache_read_tokens"] + second["usage"]["cache_read_tokens"]


def test_each_attempt_names_the_session_that_agentrun_kept_in_the_work_folder(tmp_path):
    end = json.loads((AGENT_LOGS / "session-end.jsonl").read_text())
    ran = recall(tmp_path, {"01": [{"judged": GOOD_FIRST, "end": end}], "02": [GOOD_SECOND]})
    summary = json.loads(ran.stdout)["abstract"]
    argv = ran.calls[0]["argv"]
    sessions = tmp_path / "recall" / "work" / RUN / "abstract" / "sessions"
    assert (argv[argv.index("--session-dir") + 1], tmp_path / summary["sessions"]) == (str(sessions), sessions)
    assert [each["session"] for each in summary["attempts"]["01"]] == [end["session_id"]]


def test_two_runs_started_in_the_same_second_get_their_own_names(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    assert (ran.code, json.loads(ran.stdout)["run"]) == (0, "20261214T093000Z-2")


def test_a_run_that_another_axv_is_judging_is_not_judged_twice(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    with (tmp_path / "recall" / "work" / RUN / "lock").open("a") as held:
        fcntl.flock(held, fcntl.LOCK_EX)
        ran = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    assert (ran.code, ran.calls) == (1, [])
    assert "is judging run 20261214T093000Z" in ran.stderr


def test_on_a_terminal_the_result_is_a_summary_for_people_that_names_what_is_missing(tmp_path):
    unclear = rows()[6] | {"interest": "cannot_judge", "reason": "unclear", "why": "摘要没说清贡献。"}
    recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [text([unclear, *rows()[7:]])]})
    fake_agentrun(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST]})
    shown = ran_in(tmp_path, "recall", "--step", "abstract", *IDS, "--resume", "20261214T093000Z", stdout=Terminal()).stdout
    title = json.loads((result_of(tmp_path) / "abstract" / "papers.jsonl").read_text().splitlines()[6])["title"]
    assert not shown.lstrip().startswith("{")
    assert "Judged 6 of 12 papers, so the step is incomplete" in shown
    assert unclear["id"] in shown
    assert title[:30] in shown
    assert "01" in shown.split("Unfinished chunks")[1]


def test_a_run_of_a_day_leaves_out_the_withdrawn_papers_and_says_which(tmp_path):
    ran = recall(tmp_path, {"01": [REJECTED]}, asked=["2026-06-05"])
    summary = json.loads(ran.stdout)
    run = tmp_path / "recall" / "runs" / "date-2026-06-05" / "20261214T093000Z"
    assert ran.code == 1
    assert [paper["id"] for paper in summary["withdrawn"]] == ["2606.05633"]
    assert summary["papers"] == 28
    assert "2606.05633" not in (run / "abstract" / "papers.jsonl").read_text()
    assert "Left out 1 withdrawn paper: 2606.05633" in ran.stderr


def test_the_judgments_are_compared_with_the_expectations_and_the_ones_that_differ_come_with_their_reasons(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out  # 应当判为不想看\nhttps://arxiv.org/abs/2606.03381 out\n")
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--expect", "cases.txt")
    compared = json.loads(ran.stdout)["expectations"]
    [missed] = compared["not_as_expected"]
    assert (compared["papers"], compared["as_expected"], compared["unjudged"]) == (3, 2, [])
    assert (missed["id"], missed["expected"], missed["judged"], missed["why"]) == (
        "2606.03770",
        "out",
        " · ".join(["beyond related", *rows()[1]["directions"]]),
        rows()[1]["why"],
    )
    assert missed["title"].startswith("E2LLM")


def test_on_a_terminal_the_papers_not_as_expected_are_listed_with_the_reason_of_the_agent(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    fake_agentrun(tmp_path, {"02": [BROKEN_FIRST, BROKEN_FIRST]})
    terminal = ran_in(tmp_path, "recall", "--step", "abstract", *IDS, "--resume", "20261214T093000Z", "--expect", "cases.txt", stdout=Terminal())
    shown = "".join(plain(terminal.stdout).split())
    assert "1of2asexpected" in shown
    assert "2606.03770" in shown
    assert "".join(rows()[1]["why"].split()) in shown


def test_one_file_can_name_the_papers_and_hold_their_expectations(tmp_path):
    lines = [f"{paper} {'in' if number % 2 else 'out'}" for number, paper in enumerate(IDS)]
    (tmp_path / "cases.txt").write_text("# 12 篇\n" + "\n".join(lines) + "\n")
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--expect", "cases.txt", asked=["cases.txt"])
    summary = json.loads(ran.stdout)
    assert (ran.code, summary["run"], summary["ids"]) == (0, "20261214T093000Z", IDS)
    assert summary["expectations"]["papers"] == 12


def test_expectations_of_papers_the_run_does_not_judge_are_refused_before_any_run_is_made(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.05633 out\n")
    ran = recall(tmp_path, {}, "--expect", "cases.txt")
    assert (ran.code, ran.calls) == (1, [])
    assert "expects papers this run does not judge: 2606.05633" in ran.stderr
    assert not (tmp_path / "recall").exists()


def test_each_command_refuses_expectations_that_only_a_step_it_does_not_run_can_meet_before_any_run_is_made(tmp_path):
    for command, wanted in (("abstract", "skim+"), ("abstract", "skim"), ("main-text", "featured"), ("main-text", "featured+")):
        (tmp_path / "cases.txt").write_text(f"2606.04031 out\n2606.03770 {wanted}\n")
        ran = recall(tmp_path, {}, "--expect", "cases.txt", command=command)
        assert (ran.code, ran.calls) == (1, [])
        assert f"cases.txt line 2: {wanted} is decided by a step this command does not run" in ran.stderr
    (tmp_path / "cases.txt").write_text("2606.04031 out+\n")
    ran = recall(tmp_path, {}, "--expect", "cases.txt", command="main-text")
    assert ran.code == 1
    assert "cases.txt line 1: write a paper, then interested, skim, related or out, or interested+, skim+ or related+" in ran.stderr
    assert not (tmp_path / "recall").exists()


def test_papers_that_cannot_be_judged_are_refused_before_any_run_is_made(tmp_path):
    expected = {
        ("2026-06-05", "2606.04031"): (1, "the batch of 2026-06-05 does not hold every paper named: 2606.04031"),
        ("2026-06-04", "2026-06-05"): (2, "name one DATE, not 2"),
        ("2026-06-06",): (1, "2026-06-06 is a Saturday, and arXiv announces no batch on weekends"),
        ("2606.04031", "2606.99999", "2607.00001v2"): (1, "does not hold 2606.99999, 2607.00001"),
        ("arxiv.org/abs/2606.04031",): (2, "no file of that name exists either"),
    }
    for asked, (exit_code, message) in expected.items():
        ran = recall(tmp_path, {}, asked=asked)
        assert (ran.code, ran.calls) == (exit_code, [])
        assert message in ran.stderr
    assert not (tmp_path / "recall").exists()


def test_the_taste_and_instructions_named_on_the_command_line_are_the_ones_the_agents_read_and_a_resumed_run_keeps_its_own(tmp_path):
    skills = FIXTURES.parents[3] / "src" / "axv" / "skills"
    taste, instructions = tmp_path / "taste.md", tmp_path / "abstract.md"
    taste.write_text((skills / "recall" / "taste.md").read_text() + "\n只看标题。\n")
    instructions.write_text((skills / "recall" / "abstract" / "instructions.md").read_text() + "\n只看摘要。\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]}, "--taste", "taste.md", "--abstract-instructions", "abstract.md")
    chunk = tmp_path / "recall" / "work" / RUN / "abstract" / "chunks" / "01"
    assert (chunk / ".skills" / "recall" / "taste.md").read_text() == taste.read_text()
    assert (chunk / ".skills" / "recall" / "instructions.md").read_text() == instructions.read_text()
    ran = recall(tmp_path, {}, "--resume", "20261214T093000Z", "--abstract-instructions", "other.md")
    assert (ran.code, ran.calls) == (1, [])
    assert "a resumed run keeps it, so leave the option out" in ran.stderr
    ran = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z", "--taste", "taste.md", "--abstract-instructions", "./abstract.md")
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["02"]), ran.stderr


def test_instructions_whose_example_breaks_the_schema_are_refused_before_any_agent_starts(tmp_path):
    instructions = (FIXTURES.parents[3] / "src" / "axv" / "skills" / "recall" / "abstract" / "instructions.md").read_text()
    (tmp_path / "abstract.md").write_text(edited(instructions, '"interest": "beyond"', '"interest": "maybe"', 1))
    ran = recall(tmp_path, {}, "--abstract-instructions", "abstract.md")
    assert (ran.code, ran.calls) == (1, [])
    assert "abstract.md 的示例 0000.00001 不合格" in ran.stderr
    assert list((tmp_path / "recall" / "runs" / LABEL).iterdir()) == []


def test_ctrl_c_while_the_run_is_made_leaves_no_half_made_run_and_no_traceback(tmp_path, monkeypatch):
    def interrupted(*_arguments):
        raise KeyboardInterrupt

    monkeypatch.setattr("axv.pipeline.recall.abstract.write_pages", interrupted)
    ran = recall(tmp_path, {})
    assert (ran.code, ran.stdout, ran.stderr.splitlines()[1:], ran.calls) == (1, "", ["axv: interrupted"], [])
    assert list((tmp_path / "recall" / "runs" / LABEL).iterdir()) == []
    assert list((tmp_path / "recall" / "work" / LABEL).iterdir()) == []


@pytest.mark.parametrize(
    ("answer", "blocker"),
    [(REJECTED, "rejected"), (UNKNOWN_MODEL, "unknown model")],
)
def test_on_a_terminal_a_run_the_agents_cannot_run_shows_why_and_what_to_do(tmp_path, answer, blocker):
    ran = recall(tmp_path, {"01": [answer, answer], "02": [GOOD_SECOND]})
    cannot = json.loads(ran.stdout)["abstract"]["cannot_run"]
    shown = ran_in(tmp_path, "status", RUN, stdout=Terminal()).stdout
    flat = " ".join(plain(shown).split())
    assert f"The agents cannot run ({blocker}): {' '.join(cannot['detail'].split())}" in flat
    assert " ".join(cannot["fix"].split()) in flat


@pytest.mark.parametrize("command", [command for command, steps in FLOW.commands.items() if steps[-1].expected])
def test_the_help_of_each_command_explains_every_value_its_expectations_may_name(tmp_path, command, capsys):
    assert run([*command.split(), "--help"], tmp_path, tmp_path / "home").code == 0
    explained = set(re.findall(r"^    (\w+) {2,}", capsys.readouterr().out.split("What it should get is one of these:")[1], re.MULTILINE))
    assert explained == {value for step in FLOW.commands[command] for value in step.expected}
