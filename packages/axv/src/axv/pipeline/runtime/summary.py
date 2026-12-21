from collections.abc import Mapping, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any

from axv.pipeline.runtime.agents.chunks import chunk_folders
from axv.pipeline.runtime.agents.history import Attempt, usage_total
from axv.pipeline.runtime.agents.judge import ATTEMPTS, CANNOT_START, INTERRUPTED, LIMIT, REJECTED, UNKNOWN_MODEL
from axv.pipeline.runtime.phrases import counted, one_line
from axv.pipeline.runtime.runs import Run, located, read_jsonl
from axv.skills.checking import JUDGED

JUDGMENTS = "judgments.jsonl"
SUMMARY = "summary.json"
SHOWN_PROBLEMS = 5
PASSED = "passed"
FAILED = "failed"
NOT_STARTED = "not_started"
CANNOT_RUN = "cannot_run"
FINISHED = "finished"
UNFINISHED = "unfinished"
FIXES = {
    CANNOT_START: (
        "This is about the machine, not the papers: agentrun itself could not be started."
        " Fix what the message names, then go on with axv {stage} --resume {run}"
    ),
    REJECTED: (
        "This is about the machine, not the papers: agentrun refused to start the agents."
        " Fix what its message names, then go on with axv {stage} --resume {run}"
    ),
    UNKNOWN_MODEL: "The model {model} is not available to the agents. A run keeps its model, so start a new run with another --model or model in the config",
}


def judgments_of(run: Run, passed: Sequence[str]) -> list[dict[str, Any]]:
    return [{"chunk": chunk.name, **row} for chunk in chunk_folders(run) if chunk.name in passed for row in read_jsonl(chunk / JUDGED)]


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


def cannot_run_part(history: Mapping[str, Sequence[Attempt]], invocation: int, run: str, models: Mapping[str, str]) -> dict[str, str]:
    blocked = [each for tried in history.values() for each in tried if each.invocation == invocation and each.blocker]
    if not blocked:
        return {}
    first = min(blocked, key=lambda each: each.started_at)
    model = " or ".join(dict.fromkeys(models.values()))
    return {"blocker": first.blocker, "detail": first.detail, "fix": FIXES[first.blocker].format(run=run, stage=run.split("/", maxsplit=1)[0], model=model)}


def unfinished_text(summary: Mapping[str, Any], titles: Mapping[str, str], folder: Path, full_name: str) -> str:
    step = next(step for step in summary["steps"] if summary[step]["ended"] != FINISHED)
    part = summary[step]
    states: dict[str, str] = part["states"]
    by_state = {state: [name for name, each in states.items() if each == state] for state in set(states.values())}
    lines = [f"{OPENINGS[summary['ended']]}, in its {titles[step]} step"]
    if part.get("cannot_run"):
        cannot = part["cannot_run"]
        lines.append(f"The agents cannot run: {cannot['detail']}")
        lines.append(cannot["fix"])
    if by_state.get(LIMIT):
        lines.append(f"Reached the usage limit: {', '.join(by_state[LIMIT])}; these attempts do not count toward the {ATTEMPTS} attempts of a chunk")
    for name in by_state.get(FAILED, []):
        now = [each for each in part["attempts"][name] if each["invocation"] == len(part["invocations"])]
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
    lines += [f"Used paths outside its folder: {name}: {', '.join(found)}" for name, found in part["outside"].items()]
    unjudged = part["unjudged_papers"]
    where = located(part["result"], folder) / SUMMARY
    lines.append(f"{len(unjudged)} of {counted(part['papers'], 'paper')} have no judgment; their ids are under unjudged_papers in {where}")
    if summary["ended"] != CANNOT_RUN:
        lines.append(f"To go on with this run: axv {full_name.split('/', maxsplit=1)[0]} --resume {full_name}")
    return "\n".join(lines) + "\n"


OPENINGS = {
    INTERRUPTED: "Interrupted, so the run is unfinished",
    LIMIT: "Stopped at the usage limit of the agents, so the run is unfinished",
    CANNOT_RUN: "Stopped because the agents cannot run, so the run is unfinished",
    UNFINISHED: "The run is unfinished",
}
