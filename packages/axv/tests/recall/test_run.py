import fcntl
import hashlib
import io
import json
import re
import sys
from pathlib import Path

from support import offline

from axv.cli import main

FIXTURES = Path(__file__).parent.parent / "fixtures" / "recall"
IDS = [json.loads(line)["id"] for line in (FIXTURES / "chunk" / "papers.jsonl").read_text().splitlines()]
LABEL = "papers-" + hashlib.sha256(" ".join(sorted(IDS)).encode()).hexdigest()[:8]
RUN = f"{LABEL}/20261214T093000Z"
CONFIG = f'[recall]\ndir = "recall"\n\n[catalog]\ndir = "{FIXTURES / "catalog"}"\n'
FAKE_AGENTRUN = """#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).parent
chunk = Path(sys.argv[sys.argv.index("--cwd") + 1])
with (here / "calls.jsonl").open("a") as calls:
    files = sorted(str(p.relative_to(chunk)) for p in chunk.rglob("*") if p.is_file())
    calls.write(json.dumps({{"chunk": chunk.name, "argv": sys.argv[1:], "files": files}}) + "\\n")
plan = json.loads((here / "plan.json").read_text())
answer = plan[chunk.name].pop(0)
(here / "plan.json").write_text(json.dumps(plan))
if isinstance(answer, str):
    answer = {{"judged": answer}}
if "judged" in answer:
    (chunk / "judged.jsonl").write_text(answer["judged"])
sys.stderr.write(answer.get("stderr", ""))
print(json.dumps(answer.get("end", {{"type": "end", "status": "finished"}})))
sys.exit(answer.get("exit", 0))
"""


def rows():
    return [json.loads(line) for line in (FIXTURES / "chunk" / "judged.jsonl").read_text().splitlines()]


def text(judged):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in judged)


GOOD_FIRST, GOOD_SECOND = text(rows()[:6]), text(rows()[6:])
BROKEN_FIRST = text([rows()[0] | {"interest": "maybe"}, *rows()[1:6]])
LIMIT = {"exit": 4, "stderr": "usage limit reached"}
REJECTED = {"exit": 2, "stderr": "agentrun: the sandbox cannot start", "end": {"type": "end", "status": "rejected", "detail": "the sandbox cannot start"}}
UNKNOWN_MODEL = {
    "exit": 1,
    "stderr": (FIXTURES / "unknown-model.stderr.txt").read_text(),
    "end": json.loads((FIXTURES / "unknown-model.end.jsonl").read_text()),
}


def environment(tmp_path, stdout=None, stderr=None):
    variables = {"PATH": str(tmp_path / "bin")}
    return offline.environment(tmp_path, tmp_path / "home", variables=variables, stdout=stdout or io.StringIO(), stderr=stderr or io.StringIO())


def recall(tmp_path, plan, *arguments, asked=IDS):
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir(exist_ok=True)
    (bin_folder / "calls.jsonl").unlink(missing_ok=True)
    (bin_folder / "calls.jsonl").touch()
    fake = bin_folder / "agentrun"
    fake.write_text(FAKE_AGENTRUN.format(python=sys.executable))
    fake.chmod(0o755)
    (bin_folder / "plan.json").write_text(json.dumps(plan))
    if not (tmp_path / "axv.toml").exists():
        (tmp_path / "axv.toml").write_text(CONFIG)
    stdout, stderr = io.StringIO(), io.StringIO()
    code = main(["recall", "run", *asked, "--chunk-size", "6", "--concurrency", "1", *arguments], environment(tmp_path, stdout, stderr))
    calls = [json.loads(line) for line in (bin_folder / "calls.jsonl").read_text().splitlines()]
    return code, stdout.getvalue(), stderr.getvalue(), calls


def result_of(tmp_path, name=RUN):
    return tmp_path / "recall" / "runs" / name


def judged_ids(run):
    return [row["id"] for row in map(json.loads, (run / "judgments.jsonl").read_text().splitlines())]


def test_a_chunk_that_fails_the_check_is_judged_again_and_the_run_is_summed_up(tmp_path):
    code, stdout, _stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, GOOD_FIRST], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)
    assert code == 0
    assert stdout.count("\n") == 1
    assert [call["chunk"] for call in calls] == ["01", "01", "02"]
    assert [len(tried) for tried in summary["attempts"].values()] == [2, 1]
    assert summary["attempts"]["01"][0]["problems"][0].startswith("第 1 行（2606.04031）")
    assert summary["judged_by_attempt"] == {"01": 2, "02": 1}
    assert summary["complete"] is True
    assert summary["statistics"]["counts"] == {"want": 2, "unsure": 2, "cannot_judge": 0, "no": 8}
    assert judged_ids(result_of(tmp_path)) == [row["id"] for row in rows()]
    assert json.loads((result_of(tmp_path) / "summary.json").read_text()) == summary


def test_a_chunk_that_fails_twice_is_given_up_while_the_others_finish_and_their_judgments_are_written(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)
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
    last = json.loads(stdout)["attempts"]["01"][-1]
    assert (code, [call["chunk"] for call in calls]) == (3, ["01", "01", "02"])
    assert (last["status"], last["detail"], last["problems"]) == ("failed", "Traceback (most recent call last): boom", ["还没有 judged.jsonl"])


def test_a_resumed_run_judges_only_the_chunks_that_have_not_passed_and_keeps_every_attempt(tmp_path):
    code, _stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    assert code == 3
    code, stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(stdout)
    assert code == 0
    assert [call["chunk"] for call in calls] == ["02"]
    assert [(each["number"], each["invocation"], each["passed"]) for each in summary["attempts"]["02"]] == [(1, 1, False), (2, 1, False), (3, 2, True)]
    assert summary["judged_by_attempt"] == {"01": 1, "02": 3}
    assert (summary["resumed"], [each["ended"] for each in summary["invocations"]]) == (1, ["unfinished", "finished"])
    assert summary["statistics"]["papers"] == 12


def test_a_resumed_run_keeps_its_model(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    stderr = io.StringIO()
    assert main(["recall", "run", *IDS, "--resume", "20261214T093000Z", "--model", "opus"], environment(tmp_path, stderr=stderr)) == 1
    assert "was started with model sonnet" in stderr.getvalue()


def test_a_resumed_run_keeps_its_guideline_and_check_when_the_config_and_the_package_change(tmp_path):
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    (tmp_path / "axv.toml").write_text(CONFIG.replace('dir = "recall"', 'dir = "recall"\nguideline = "gone.md"'))
    kept = result_of(tmp_path) / "skill" / "check.py"
    kept.write_text(
        kept.read_text().replace("def main() -> None:\n", 'def main() -> None:\n    if Path(sys.argv[-1]).name == "02":\n        sys.exit("kept check")\n')
    )
    code, stdout, _stderr, calls = recall(tmp_path, {"02": [GOOD_SECOND, GOOD_SECOND]}, "--resume", "20261214T093000Z")
    summary = json.loads(stdout)
    assert code == 3
    assert summary["attempts"]["02"][-1]["problems"] == ["kept check"]
    assert len(calls) == 2


def test_each_agent_works_in_its_own_folder_with_the_skill_and_without_the_expectations(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out  # 优化理论\n")
    _code, _stdout, _stderr, calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--extra", "只看标题", "--expect", "cases.txt")
    argv = calls[0]["argv"]
    work = tmp_path / "recall" / "work" / RUN
    assert argv[argv.index("--cwd") + 1] == str(work / "chunks" / "01")
    assert "只看标题" in argv[argv.index("--prompt") + 1]
    assert "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1" in argv
    assert {".skills/recall/SKILL.md", ".skills/recall/guideline.md", ".skills/recall/check.py", "papers.jsonl", "pages/01.md"} <= set(calls[0]["files"])
    assert "优化理论" not in "".join(path.read_text() for path in work.rglob("*") if path.is_file() and path.suffix in {".md", ".jsonl", ".json"})
    kept = ["attempts.jsonl", "invocations.json", "judgments.jsonl", "logs", "papers.jsonl", "run.json", "skill", "summary.json"]
    assert sorted(path.name for path in result_of(tmp_path).iterdir()) == kept
    assert sorted(path.name for path in work.iterdir()) == ["chunks", "lock", "logs"]


def test_the_usage_limit_stops_new_sessions_and_is_not_taken_for_a_failed_check(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [BROKEN_FIRST, LIMIT], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)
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
    assert json.loads(stdout)["statistics"]["papers"] == 12


def test_a_sandbox_that_cannot_start_stops_every_chunk_at_once_and_says_what_to_fix(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [REJECTED, REJECTED], "02": [GOOD_SECOND]})
    summary = json.loads(stdout)
    assert code == 5
    assert len(calls) == 1
    assert summary["states"] == {"01": "cannot_run", "02": "not_started"}
    assert summary["cannot_run"]["blocker"] == "rejected"
    assert "Fix what its message names, then go on with --resume 20261214T093000Z" in stderr


def test_an_unknown_model_stops_every_chunk_at_once_and_does_not_offer_a_resume_that_keeps_it(tmp_path):
    code, stdout, stderr, calls = recall(tmp_path, {"01": [UNKNOWN_MODEL, UNKNOWN_MODEL], "02": [GOOD_SECOND]})
    assert (code, len(calls)) == (5, 1)
    assert json.loads(stdout)["cannot_run"]["blocker"] == "unknown_model"
    assert "start a new run with another --model" in stderr
    assert "--resume" not in stderr


def test_the_tokens_and_cost_of_each_session_are_summed(tmp_path):
    first, second = (json.loads(line) for line in (FIXTURES / "end-events.jsonl").read_text().splitlines())
    _code, stdout, _stderr, _calls = recall(tmp_path, {"01": [{"judged": GOOD_FIRST, "end": first}], "02": [{"judged": GOOD_SECOND, "end": second}]})
    summary = json.loads(stdout)
    assert summary["usage_by_chunk"]["01"]["output_tokens"] == first["usage"]["output_tokens"]
    assert summary["usage"]["cost_usd"] == round(first["usage"]["cost_usd"] + second["usage"]["cost_usd"], 6)
    assert summary["usage"]["cache_read_tokens"] == first["usage"]["cache_read_tokens"] + second["usage"]["cache_read_tokens"]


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


class Terminal(io.StringIO):
    def isatty(self):
        return True


def test_on_a_terminal_the_result_is_a_summary_for_people_that_names_what_is_missing(tmp_path):
    unclear = rows()[6] | {"interest": "cannot_judge", "reason": "unclear", "question": None, "why": "摘要没说清贡献。"}
    recall(tmp_path, {"01": [BROKEN_FIRST, BROKEN_FIRST], "02": [text([unclear, *rows()[7:]])]})
    stdout = Terminal()
    main(["recall", "run", *IDS, "--resume", "20261214T093000Z"], environment(tmp_path, stdout=stdout))
    shown = stdout.getvalue()
    title = json.loads((result_of(tmp_path) / "papers.jsonl").read_text().splitlines()[6])["title"]
    assert not shown.lstrip().startswith("{")
    assert "judged 6 of 12 papers, so it is incomplete" in shown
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
    assert "2606.05633" not in (run / "papers.jsonl").read_text()
    assert "Left out 1 withdrawn paper: 2606.05633" in stderr


def test_the_judgments_are_compared_with_the_expectations_and_the_ones_that_differ_come_with_their_reasons(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out  # 应当判为不想看\nhttps://arxiv.org/abs/2606.03381 in\n")
    _code, stdout, _stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]}, "--expect", "cases.txt")
    compared = json.loads(stdout)["expectations"]
    [missed] = compared["not_as_expected"]
    assert (compared["papers"], compared["as_expected"], compared["unjudged"]) == (3, 2, [])
    assert (missed["id"], missed["expected"], missed["interest"], missed["why"]) == ("2606.03770", "out", "want", rows()[1]["why"])
    assert missed["title"].startswith("E2LLM")


def test_on_a_terminal_the_papers_not_as_expected_are_listed_with_the_reason_of_the_agent(tmp_path):
    (tmp_path / "cases.txt").write_text("2606.04031 out\n2606.03770 out\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]})
    stdout = Terminal()
    main(["recall", "run", *IDS, "--resume", "20261214T093000Z", "--expect", "cases.txt"], environment(tmp_path, stdout=stdout))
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


def test_the_guideline_named_on_the_command_line_is_the_one_the_agents_read_and_a_resumed_run_keeps_its_own(tmp_path):
    guideline = tmp_path / "tighter.md"
    guideline.write_text((FIXTURES.parent.parent.parent / "src" / "axv" / "skills" / "recall" / "guideline.md").read_text() + "\n只看标题。\n")
    recall(tmp_path, {"01": [GOOD_FIRST], "02": [BROKEN_FIRST, BROKEN_FIRST]}, "--guideline", "tighter.md")
    chunk = tmp_path / "recall" / "work" / RUN / "chunks" / "01"
    assert (chunk / ".skills" / "recall" / "guideline.md").read_text() == guideline.read_text()
    assert json.loads((result_of(tmp_path) / "run.json").read_text())["guideline"] == str(guideline)
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--resume", "20261214T093000Z", "--guideline", "other.md")
    assert (code, calls) == (1, [])
    assert "a resumed run keeps it, so leave out --guideline" in stderr


def test_ctrl_c_while_the_run_is_made_leaves_no_half_made_run_and_no_traceback(tmp_path, monkeypatch):
    def interrupted(*_arguments):
        raise KeyboardInterrupt

    monkeypatch.setattr("axv.recall.stage.write_chunk", interrupted)
    code, stdout, stderr, calls = recall(tmp_path, {})
    assert (code, stdout, stderr, calls) == (130, "", "axv: interrupted\n", [])
    assert list((tmp_path / "recall" / "runs" / LABEL).iterdir()) == []
    assert list((tmp_path / "recall" / "work" / LABEL).iterdir()) == []
