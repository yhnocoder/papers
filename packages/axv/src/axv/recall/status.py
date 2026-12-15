import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from axv.errors import AxvError
from axv.recall.history import ATTEMPTS_FILE, INVOCATIONS_FILE, Attempt
from axv.recall.lock import Holder, holder
from axv.recall.sessions import ATTEMPTS, INTERRUPTED, LIMIT, LOGS, parsed
from axv.recall.skill import ABSTRACT, FEATURED, MAIN_TEXT
from axv.recall.stage import PAPERS, RESULTS, RUN, Run, chunk_folders
from axv.recall.summary import FINISHED, SUMMARY

WAITING = "waiting"
PREPARING = "preparing"
JUDGING = "judging"
STOPPED = "stopped"
ENTERED = {ABSTRACT: "enters_main_text", MAIN_TEXT: "enters_featured", FEATURED: "counts"}


class StatusError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Found:
    run: Run
    described: Mapping[str, Any]


def lines_of(path: Path) -> list[Any]:
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    whole = text.splitlines() if text.endswith("\n") else text.splitlines()[:-1]
    return [row for line in whole if line.strip() and (row := parsed(line.encode())) is not None]


def json_of(path: Path) -> Any:  # noqa: ANN401
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return None


def found_runs(folder: Path) -> list[Found]:
    runs = folder / RESULTS
    found: list[Found] = []
    for label in sorted(runs.iterdir()) if runs.is_dir() else []:
        for result in sorted(label.iterdir()) if label.is_dir() else []:
            described = json_of(result / RUN)
            if isinstance(described, dict) and "steps" in described:
                found.append(Found(Run.at(folder, label.name, result.name), cast("dict[str, Any]", described)))
    return found


def named_run(folder: Path, name: str) -> Found:
    every = found_runs(folder)
    matching = [each for each in every if name in (each.run.name, f"{each.run.label}/{each.run.name}")]
    if not matching:
        raise StatusError(f"no run named {name} is in {folder / RESULTS}; axv recall status lists the runs at work")
    if len(matching) > 1:
        raise StatusError(f"{len(matching)} runs are named {name}; name one of them with its label: {', '.join(full_name(each.run) for each in matching)}")
    return matching[0]


def full_name(run: Run) -> str:
    return f"{run.label}/{run.name}"


def since(moment: str, now: datetime) -> float:
    return max(0.0, round((now - datetime.fromisoformat(moment)).total_seconds(), 1))


def modified(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def attempts_of(part: Run) -> list[Attempt]:
    return [Attempt(**row) for row in lines_of(part.result / ATTEMPTS_FILE)]


def given_up(attempts: Sequence[Attempt], invocation: int) -> list[str]:
    failing: dict[str, int] = {}
    for each in attempts:
        if each.invocation == invocation and not each.passed and not each.blocker and each.status not in (INTERRUPTED, LIMIT):
            failing[each.chunk] = failing.get(each.chunk, 0) + 1
    return sorted(chunk for chunk, count in failing.items() if count >= ATTEMPTS)


def events_of(log: Path) -> list[dict[str, Any]]:
    return [cast("dict[str, Any]", event) for event in lines_of(log) if isinstance(event, dict)]


def invocations_of(part: Run) -> list[dict[str, Any]]:
    found = json_of(part.result / INVOCATIONS_FILE)
    return cast("list[dict[str, Any]]", found) if isinstance(found, list) else []


def active_agent(log: Path, now: datetime, quiet_after: float) -> dict[str, Any]:
    chunk, number = log.name.split(".")[:2]
    events = events_of(log)
    begun = next((event["time"] for event in events if event.get("type") == "start"), None)
    last = modified(log)
    seconds = since(begun, now) if isinstance(begun, str) else round((now - last).total_seconds(), 1)
    started = [event for event in events if event.get("type") == "tool_start"]
    ended = {event.get("id") for event in events if event.get("type") == "tool"}
    latest = started[-1] if started else None
    quiet = max(0.0, round((now - last).total_seconds(), 1))
    agent: dict[str, Any] = {"chunk": chunk, "attempt": int(number), "seconds": seconds, "quiet_seconds": quiet, "quiet": quiet >= quiet_after}
    agent["tool"] = " ".join(str(latest.get("summary") or latest.get("name")).split()) if latest else None
    agent["tool_running"] = latest is not None and latest.get("id") not in ended
    return agent


def active_agents(part: Run, attempts: Sequence[Attempt], now: datetime, quiet_after: float) -> list[dict[str, Any]]:
    ended = {(each.chunk, each.number) for each in attempts}
    logs = sorted((part.result / LOGS).glob("*.jsonl")) if (part.result / LOGS).is_dir() else []
    agents = [active_agent(log, now, quiet_after) for log in logs]
    return [agent for agent in agents if (agent["chunk"], agent["attempt"]) not in ended]


def step_status(step: str, part: Run, begun: str | None, now: datetime, quiet_after: float) -> dict[str, Any]:
    invocations = invocations_of(part)
    current = invocations[-1] if invocations and (begun is None or invocations[-1]["started_at"] >= begun) else None
    attempts = attempts_of(part)
    chunks = [chunk.name for chunk in chunk_folders(part)]
    status: dict[str, Any] = {
        "state": WAITING,
        "chunks": len(chunks),
        "passed": len({each.chunk for each in attempts if each.passed}),
        "failed": len(given_up(attempts, len(invocations))) if current else 0,
        "cost_usd": round(sum(each.usage.get("cost_usd", 0) for each in attempts), 6),
        "papers": len(lines_of(part.result / PAPERS)),
    }
    if current is None:
        return status
    if current["finished_at"] is None:
        status["state"] = STOPPED if begun is None else JUDGING
    else:
        status["state"] = current["ended"]
        summary = json_of(part.result / SUMMARY)
        if isinstance(summary, dict):
            status[ENTERED[step]] = cast("dict[str, Any]", summary)["statistics"].get(ENTERED[step])
    if status["state"] == JUDGING:
        status["active"] = active_agents(part, attempts, now, quiet_after)
    return status


def run_status(found: Found, now: datetime, quiet_after: float) -> dict[str, Any]:
    run, described = found.run, found.described
    held: Holder | None = holder(run)
    running = held is not None
    begun = (held.started_at if held else None) or described["started_at"]
    steps: dict[str, dict[str, Any]] = {}
    for step in described["steps"]:
        steps[step] = step_status(step, run.part(step), begun if running else None, now, quiet_after)
    if running:
        mark_preparing(described["steps"], steps)
    status: dict[str, Any] = {"run": run.name, "label": run.label, "name": full_name(run), "running": running}
    if held is not None:
        status["pid"] = held.pid
    status |= {name: described[name] for name in ("date", "ids") if name in described}
    status |= {"papers": described["papers"], "model": described["model"], "steps_run": described["steps"], "started_at": begun}
    status |= {"elapsed": since(begun, now) if running else None, "step": current_step(described["steps"], steps), "steps": steps}
    status |= {"cost_usd": round(sum(each["cost_usd"] for each in steps.values()), 6), "quiet_after": quiet_after}
    status["agents_at_work"] = sum(len(each.get("active", [])) for each in steps.values())
    return status


def mark_preparing(order: Sequence[str], steps: dict[str, dict[str, Any]]) -> None:
    for number, step in enumerate(order):
        if steps[step]["state"] != WAITING:
            continue
        if number == 0 or steps[order[number - 1]]["state"] == FINISHED:
            steps[step]["state"] = PREPARING
        return


def current_step(order: Sequence[str], steps: Mapping[str, Mapping[str, Any]]) -> str | None:
    return next((step for step in order if steps[step]["state"] in (JUDGING, PREPARING, STOPPED)), None)


def summed_up(found: Found) -> Mapping[str, Any] | None:
    written = json_of(found.run.result / SUMMARY)
    if not isinstance(written, dict):
        return None
    summary = cast("dict[str, Any]", written)
    begun = [invocation["started_at"] for step in found.described["steps"] for invocation in invocations_of(found.run.part(step))]
    return summary if all(moment <= summary["finished_at"] for moment in begun) else None


def last_written(found: Found) -> datetime:
    parts = [found.run.part(step).result for step in found.described["steps"]]
    paths = [found.run.result / RUN, found.run.result / SUMMARY, *(part / name for part in parts for name in (INVOCATIONS_FILE, ATTEMPTS_FILE, LOGS))]
    return max(modified(path) for path in paths if path.exists())


def last_ended(runs: Sequence[Found]) -> str | None:
    return full_name(max(runs, key=last_written).run) if runs else None
