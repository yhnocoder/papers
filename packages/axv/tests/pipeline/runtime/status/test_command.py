import fcntl
import json
import os
import re
import shutil
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from support.composing import DAY, laid_out
from support.recalling import GOOD_FIRST, GOOD_SECOND, RUN, recall
from support.running import Terminal, no_pause, plain, run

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


def status(tmp_path, *arguments, stdout=None, pause=no_pause):
    return run(["status", *arguments], tmp_path, tmp_path / "home", stdout=stdout, now=lambda: NOW, pause=pause)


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
    ran = status(tmp_path)
    assert (ran.code, json.loads(ran.stdout)) == (0, {"running": [], "last_ended": FULL_NAME})
    ran = status(tmp_path, NAME)
    snapshot = json.loads(ran.stdout)
    assert snapshot["running"] is False
    assert {step: part["state"] for step, part in snapshot["steps"].items()} == {"abstract": "finished", "main-text": "stopped"}
    assert "active" not in snapshot["steps"]["main-text"]


def test_a_run_at_work_shows_each_agent_with_its_last_event_and_marks_the_quiet_ones(tmp_path):
    result = copied_run(tmp_path)
    logs = result / "main-text" / "logs"
    last_event_ago(logs / "01.1.jsonl", 301)
    last_event_ago(logs / "02.1.jsonl", 10)
    with held(tmp_path):
        listed = status(tmp_path)
        shown = status(tmp_path, NAME)
        terminal = Terminal()
        status(tmp_path, NAME, stdout=terminal)
    [running] = json.loads(listed.stdout)["running"]
    snapshot = json.loads(shown.stdout)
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
        ran = status(tmp_path, NAME)
    agents = {agent["chunk"]: agent for agent in json.loads(ran.stdout)["steps"]["main-text"]["active"]}
    assert (agents["02"]["tool"], agents["02"]["tool_running"]) == ("Read: papers/2606.06477/paper.md", True)
    assert agents["01"]["tool_running"] is False


def test_the_cost_so_far_counts_only_the_agents_that_ended(tmp_path):
    result = copied_run(tmp_path)
    abstract_cost = json.loads((result / "abstract" / "summary.json").read_text())["usage"]["cost_usd"]
    with held(tmp_path):
        ran = status(tmp_path, NAME)
    snapshot = json.loads(ran.stdout)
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

        ran = status(tmp_path, NAME, "--watch", pause=pause)
    assert (ran.code, len(pauses), json.loads(ran.stdout)["running"]) == (0, 1, False)


def test_a_run_name_that_two_runs_share_is_refused_and_both_are_named(tmp_path):
    copied_run(tmp_path)
    copied_run(tmp_path, "papers-00000000")
    ran = status(tmp_path, "20261215T055148Z")
    assert ran.code == 1
    assert "recall/papers-00000000/20261215T055148Z, recall/papers-466d1e17/20261215T055148Z" in ran.stderr
    ran = status(tmp_path, NAME)
    assert (ran.code, json.loads(ran.stdout)["label"]) == (0, "papers-466d1e17")


@pytest.mark.parametrize("arguments", [(), ("--watch",)])
def test_a_run_that_ended_shows_the_summary_it_printed(tmp_path, arguments):
    ran = recall(tmp_path, {"01": [GOOD_FIRST], "02": [GOOD_SECOND]})
    assert ran.code == 0
    assert ran.stderr.splitlines()[0] == f"Started run recall/{RUN}; axv status recall/{RUN} shows how it goes"
    shown = run(["status", RUN, *arguments], tmp_path, tmp_path / "home")
    assert shown.code == 0
    assert shown.stdout == ran.stdout


@pytest.mark.parametrize("name", ["papers-39e58791/20261216T153814Z", "papers-111ab7f3/20261216T162942Z"])
def test_a_run_summed_up_by_an_earlier_axv_is_shown_with_its_cost_and_a_pointer_to_its_statistics(tmp_path, name):
    shutil.copytree(STATUS_FIXTURES / "earlier-runs", tmp_path / "recall")
    (tmp_path / "axv.toml").write_text('[pipeline]\ndir = "."\n')
    terminal = Terminal()
    ran = status(tmp_path, name, stdout=terminal)
    shown = " ".join(plain(terminal.getvalue()).split())
    assert (ran.code, ran.stderr) == (0, "")
    assert "Summed up by an earlier axv, so its statistics are shown only in" in shown
    assert "Cost: $" in shown


def test_a_finder_file_beside_the_runs_of_a_day_is_not_taken_for_a_run(tmp_path):
    copied_run(tmp_path)
    shutil.copyfile(STATUS_FIXTURES / "finder.DS_Store", tmp_path / "recall" / "runs" / "papers-466d1e17" / ".DS_Store")
    ran = status(tmp_path)
    assert (ran.code, json.loads(ran.stdout)) == (0, {"running": [], "last_ended": FULL_NAME})
    ran = status(tmp_path, NAME)
    assert (ran.code, json.loads(ran.stdout)["running"]) == (0, False)


def test_a_day_shows_for_each_step_the_run_of_its_current_result_and_a_later_run_that_stopped(tmp_path):
    laid_out(tmp_path)
    killed = tmp_path / "data" / "recall" / "runs" / f"date-{DAY}" / "20261219T000000Z"
    shutil.copytree(KILLED / "runs" / NAME, killed)
    ran = run(["status", DAY], tmp_path, tmp_path / "home")
    shown = json.loads(ran.stdout)
    current = {
        "abstract": "recall/date-2026-12-11/20261217T023543Z",
        "main-text": "recall/date-2026-12-11/20261217T031336Z",
        "curate": "curate/date-2026-12-11/20261217T031923Z-2",
        "reading": "reading/date-2026-12-11/20261218T112856Z",
        "translate": "translate/date-2026-12-11/20261218T114304Z",
        "compose": None,
    }
    assert ran.code == 0
    assert {step: held["current"] for step, held in shown["steps"].items()} == current
    assert {step: held["state"] for step, held in shown["steps"].items()} == dict.fromkeys(current, "done") | {"compose": "not run"}
    assert not any(held["published"] for held in shown["steps"].values())
    assert (shown["steps"]["abstract"]["stopped"], shown["steps"]["main-text"]["stopped"]) == (None, f"recall/date-{DAY}/{killed.name}")
    drawn = " ".join(plain(run(["status", DAY], tmp_path, tmp_path / "home", stdout=Terminal()).stdout).split())
    assert f"axv recall --resume recall/date-{DAY}/{killed.name} goes on with it" in drawn


def test_a_day_refuses_watch_which_follows_one_run(tmp_path):
    ran = status(tmp_path, "2026-12-11", "--watch")
    assert ran.code == 2
    assert "--watch follows one run" in ran.stderr
