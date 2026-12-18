import fcntl
import io
import json
import os
import re
import shutil
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from support import offline
from support.recalling import GOOD_FIRST, GOOD_SECOND, RUN, Terminal, recall

from axv.cli import main

STATUS_FIXTURES = Path(__file__).parents[3] / "fixtures" / "pipeline" / "runtime" / "status"
KILLED = STATUS_FIXTURES / "killed"
NAME = "papers-466d1e17/20261215T055148Z"
FULL_NAME = f"recall/{NAME}"
NOW = datetime(2026, 12, 15, 5, 52, 40, tzinfo=UTC)


def copied_run(tmp_path, label="papers-466d1e17"):
    for kind in ("runs", "work"):
        shutil.copytree(KILLED / kind / "papers-466d1e17", tmp_path / "recall" / kind / label, dirs_exist_ok=True)
    (tmp_path / "axv.toml").write_text('[pipeline]\ndir = "."\n')
    return tmp_path / "recall" / "runs" / NAME


def status(tmp_path, *arguments, stdout=None, pause=offline.no_pause):
    stdout = stdout or io.StringIO()
    stderr = io.StringIO()
    environment = offline.environment(tmp_path, tmp_path / "home", stdout=stdout, stderr=stderr, now=lambda: NOW, pause=pause)
    code = main(["status", *arguments], environment)
    return code, stdout.getvalue(), stderr.getvalue()


@contextmanager
def held(tmp_path, name=NAME):
    with (tmp_path / "recall" / "work" / name / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield lock


def last_event_ago(log, seconds):
    moment = (NOW - timedelta(seconds=seconds)).timestamp()
    os.utime(log, (moment, moment))


def test_a_run_whose_axv_was_killed_is_not_at_work_and_shows_where_it_stopped(tmp_path):
    copied_run(tmp_path)
    code, listed, _stderr = status(tmp_path)
    assert (code, json.loads(listed)) == (0, {"running": [], "last_ended": FULL_NAME})
    _code, shown, _stderr = status(tmp_path, NAME)
    snapshot = json.loads(shown)
    assert snapshot["running"] is False
    assert {step: part["state"] for step, part in snapshot["steps"].items()} == {"abstract": "finished", "main-text": "stopped"}
    assert "active" not in snapshot["steps"]["main-text"]


def test_a_run_at_work_shows_each_agent_with_its_last_event_and_marks_the_quiet_ones(tmp_path):
    result = copied_run(tmp_path)
    logs = result / "main-text" / "logs"
    last_event_ago(logs / "01.1.jsonl", 301)
    last_event_ago(logs / "02.1.jsonl", 10)
    with held(tmp_path):
        _code, listed, _stderr = status(tmp_path)
        _code, shown, _stderr = status(tmp_path, NAME)
        terminal = Terminal()
        status(tmp_path, NAME, stdout=terminal)
    [running] = json.loads(listed)["running"]
    snapshot = json.loads(shown)
    assert running["name"] == snapshot["name"] == FULL_NAME
    assert (snapshot["step"], snapshot["steps"]["main-text"]["state"]) == ("main-text", "judging")
    agents = {agent["chunk"]: agent for agent in snapshot["steps"]["main-text"]["active"]}
    assert {chunk: (agent["attempt"], agent["quiet"], agent["quiet_seconds"]) for chunk, agent in agents.items()} == {
        "01": (1, True, 301),
        "02": (1, False, 10),
    }
    assert agents["02"]["seconds"] == 20.0
    assert agents["02"]["tool"] == "Read: papers/2606.06477/paper.md"
    assert re.search(r"⚠ quiet 5m 01s", terminal.getvalue())


def test_the_tool_an_agent_is_using_is_told_from_the_one_it_used_last(tmp_path):
    log = copied_run(tmp_path) / "main-text" / "logs" / "02.1.jsonl"
    log.write_text("".join(log.read_text().splitlines(keepends=True)[:-1]))
    with held(tmp_path):
        _code, shown, _stderr = status(tmp_path, NAME)
    agents = {agent["chunk"]: agent for agent in json.loads(shown)["steps"]["main-text"]["active"]}
    assert (agents["02"]["tool"], agents["02"]["tool_running"]) == ("Read: papers/2606.06477/paper.md", True)
    assert agents["01"]["tool_running"] is False


def test_the_cost_so_far_counts_only_the_agents_that_ended(tmp_path):
    result = copied_run(tmp_path)
    abstract_cost = json.loads((result / "abstract" / "summary.json").read_text())["usage"]["cost_usd"]
    with held(tmp_path):
        _code, shown, _stderr = status(tmp_path, NAME)
    snapshot = json.loads(shown)
    assert (snapshot["steps"]["main-text"]["cost_usd"], snapshot["cost_usd"]) == (0, abstract_cost)
    assert snapshot["steps"]["abstract"]["counts"]["enters_main_text"] == 4


def test_watching_ends_when_the_run_lets_go_of_its_lock(tmp_path):
    copied_run(tmp_path)
    with held(tmp_path) as lock:
        pauses = []

        def pause(seconds):
            pauses.append(seconds)
            if len(pauses) > 3:
                raise AssertionError("still watching a run that ended")
            fcntl.flock(lock, fcntl.LOCK_UN)

        code, shown, _stderr = status(tmp_path, NAME, "--watch", pause=pause)
    assert (code, len(pauses), json.loads(shown)["running"]) == (0, 1, False)


def test_a_run_name_that_two_runs_share_is_refused_and_both_are_named(tmp_path):
    copied_run(tmp_path)
    copied_run(tmp_path, "papers-00000000")
    code, _stdout, stderr = status(tmp_path, "20261215T055148Z")
    assert code == 1
    assert "recall/papers-00000000/20261215T055148Z, recall/papers-466d1e17/20261215T055148Z" in stderr
    code, shown, _stderr = status(tmp_path, NAME)
    assert (code, json.loads(shown)["label"]) == (0, "papers-466d1e17")


@pytest.mark.parametrize("arguments", [(), ("--watch",)])
def test_a_run_that_ended_shows_the_summary_it_printed(tmp_path, arguments):
    code, stdout, stderr, _calls = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    assert code == 0
    assert stderr.splitlines()[0] == f"Started run recall/{RUN}; axv status recall/{RUN} shows how it goes"
    shown = io.StringIO()
    environment = offline.environment(tmp_path, tmp_path / "home", stdout=shown)
    assert main(["status", RUN, *arguments], environment) == 0
    assert shown.getvalue() == stdout


@pytest.mark.parametrize("name", ["papers-39e58791/20261216T153814Z", "papers-111ab7f3/20261216T162942Z"])
def test_a_run_summed_up_by_an_earlier_axv_is_shown_with_its_cost_and_a_pointer_to_its_statistics(tmp_path, name):
    shutil.copytree(STATUS_FIXTURES / "earlier-runs", tmp_path / "recall")
    (tmp_path / "axv.toml").write_text('[pipeline]\ndir = "."\n')
    terminal = Terminal()
    code, _stdout, stderr = status(tmp_path, name, stdout=terminal)
    shown = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", terminal.getvalue()).split())
    assert (code, stderr) == (0, "")
    assert "Summed up by an earlier axv, so its statistics are shown only in" in shown
    assert "Cost: $" in shown


def test_a_finder_file_beside_the_runs_of_a_day_is_not_taken_for_a_run(tmp_path):
    copied_run(tmp_path)
    shutil.copyfile(STATUS_FIXTURES / "finder.DS_Store", tmp_path / "recall" / "runs" / "papers-466d1e17" / ".DS_Store")
    code, listed, _stderr = status(tmp_path)
    assert (code, json.loads(listed)) == (0, {"running": [], "last_ended": FULL_NAME})
    code, shown, _stderr = status(tmp_path, NAME)
    assert (code, json.loads(shown)["running"]) == (0, False)
