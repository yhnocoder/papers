from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any

from axv.recall.history import Attempt, usage_total
from axv.recall.sessions import ATTEMPTS, INTERRUPTED, LIMIT, REJECTED, UNKNOWN_MODEL, counted, one_line
from axv.recall.stage import JUDGED, Run, chunk_folders, read_jsonl

JUDGMENTS = "judgments.jsonl"
SUMMARY = "summary.json"
ENTERS_RANKING = ("want", "unsure", "cannot_judge")
INTERESTS = ("want", "unsure", "cannot_judge", "no")
SHOWN_PROBLEMS = 5
PASSED = "passed"
FAILED = "failed"
NOT_STARTED = "not_started"
CANNOT_RUN = "cannot_run"
FINISHED = "finished"
UNFINISHED = "unfinished"
FIXES = {
    REJECTED: "This is about the machine, not the papers: agentrun refused to start the agents. Fix what its message names, then go on with --resume {run}",
    UNKNOWN_MODEL: "The model {model} is not available to the agents. A run keeps its model, so start a new run with another --model or model in the config",
}


def judgments_of(run: Run, passed: Sequence[str]) -> list[dict[str, Any]]:
    return [{"chunk": chunk.name, **row} for chunk in chunk_folders(run) if chunk.name in passed for row in read_jsonl(chunk / JUDGED)]


def statistics(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> dict[str, Any]:
    counts = Counter(row["interest"] for row in judgments)
    entering = sum(counts[interest] for interest in ENTERS_RANKING)
    return {
        "papers": len(judgments),
        "enters_ranking": entering,
        "enters_ranking_rate": round(entering / len(judgments), 3) if judgments else None,
        "counts": {interest: counts[interest] for interest in INTERESTS},
        "want_by_direction": dict(Counter(direction for row in judgments if row["interest"] == "want" for direction in row["directions"]).most_common()),
        "unsure_by_reason": dict(Counter(row["reason"] for row in judgments if row["interest"] == "unsure").most_common()),
        "no_by_reason": dict(Counter(row["reason"] for row in judgments if row["interest"] == "no").most_common()),
        "cannot_judge": [
            {"id": row["id"], "title": titles.get(row["id"], ""), "reason": row["reason"], "why": row["why"]}
            for row in judgments
            if row["interest"] == "cannot_judge"
        ],
    }


def chunk_state(name: str, passed: Sequence[str], tried: Sequence[Attempt], invocation: int) -> str:
    if name in passed:
        return PASSED
    now = [each for each in tried if each.invocation == invocation]
    if not now:
        return NOT_STARTED
    last = now[-1]
    if last.blocker:
        return CANNOT_RUN
    if last.status in (INTERRUPTED, LIMIT):
        return last.status
    return FAILED


def outcome(states: Mapping[str, str], signal: int | None) -> str:
    if signal is not None:
        return INTERRUPTED
    for state in (CANNOT_RUN, LIMIT):
        if state in states.values():
            return state
    return FINISHED if all(state == PASSED for state in states.values()) else UNFINISHED


def attempts_part(chunks: Sequence[str], passed: Sequence[str], history: Mapping[str, Sequence[Attempt]], invocation: int) -> dict[str, Any]:
    states = {name: chunk_state(name, passed, history.get(name, []), invocation) for name in chunks}
    judged_by = {}
    for name in passed:
        passing = [each.number for each in history.get(name, []) if each.passed]
        judged_by[name] = passing[-1] if passing else None
    every = [each for name in chunks for each in history.get(name, [])]
    return {
        "states": states,
        "judged_by_attempt": judged_by,
        "attempts": {name: [asdict(each) for each in history[name]] for name in chunks if history.get(name)},
        "usage": usage_total(every),
        "usage_by_chunk": {name: usage_total(history[name]) for name in chunks if history.get(name)},
        "outside": {name: found for name in chunks if (found := sorted({path for each in history.get(name, []) for path in each.outside}))},
    }


def cannot_run_part(history: Mapping[str, Sequence[Attempt]], invocation: int, run: str, model: str) -> dict[str, str]:
    blocked = [each for tried in history.values() for each in tried if each.invocation == invocation and each.blocker]
    if not blocked:
        return {}
    first = min(blocked, key=lambda each: each.started_at)
    return {"blocker": first.blocker, "detail": first.detail, "fix": FIXES[first.blocker].format(run=run, model=model)}


def unfinished_text(summary: Mapping[str, Any]) -> str:
    states: dict[str, str] = summary["states"]
    by_state = {state: [name for name, each in states.items() if each == state] for state in set(states.values())}
    lines = [OPENINGS[summary["ended"]]]
    if summary.get("cannot_run"):
        cannot = summary["cannot_run"]
        lines.append(f"The agents cannot run: {cannot['detail']}")
        lines.append(cannot["fix"])
    if by_state.get(LIMIT):
        lines.append(f"Reached the usage limit: {', '.join(by_state[LIMIT])}; these attempts do not count toward the {ATTEMPTS} attempts of a chunk")
    for name in by_state.get(FAILED, []):
        now = [each for each in summary["attempts"][name] if each["invocation"] == len(summary["invocations"])]
        last = now[-1]
        detail = f" ({last['detail']})" if last["detail"] else ""
        problems = last["problems"]
        lines.append(f"{name} failed {counted(len(now), 'attempt')}; the last ended as {last['status']}{detail}, and the check found:")
        lines += [f"  {one_line(problem, 160)}" for problem in problems[:SHOWN_PROBLEMS]]
        lines += [f"  and {len(problems) - SHOWN_PROBLEMS} more"] if len(problems) > SHOWN_PROBLEMS else []
    if by_state.get(INTERRUPTED):
        lines.append(f"Interrupted while judging: {', '.join(by_state[INTERRUPTED])}")
    if by_state.get(NOT_STARTED):
        lines.append(f"Not started: {', '.join(by_state[NOT_STARTED])}")
    lines += [f"Used paths outside its folder: {name}: {', '.join(found)}" for name, found in summary["outside"].items()]
    unjudged = summary["unjudged_papers"]
    where = f"{summary['result']}/{SUMMARY}"
    lines.append(f"{len(unjudged)} of {counted(summary['papers'], 'paper')} have no judgment; their ids are under unjudged_papers in {where}")
    if summary["ended"] != CANNOT_RUN:
        lines.append(f"To go on with this run: the same command with --resume {summary['run']}")
    return "\n".join(lines) + "\n"


OPENINGS = {
    INTERRUPTED: "Interrupted, so the run is unfinished",
    LIMIT: "Stopped at the usage limit of the agents, so the run is unfinished",
    CANNOT_RUN: "Stopped because the agents cannot run, so the run is unfinished",
    UNFINISHED: "The run is unfinished",
}
