import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

from axv.common.errors import AxvError
from axv.common.files import folders_in
from axv.pipeline.runtime.agents.chunks import chunk_folders
from axv.pipeline.runtime.agents.history import ATTEMPTS_FILE, INVOCATIONS_FILE, Attempt
from axv.pipeline.runtime.agents.judge import ATTEMPTS, INTERRUPTED, LIMIT, LOGS, logged_attempt, parsed
from axv.pipeline.runtime.agents.lock import Holder, holder
from axv.pipeline.runtime.runs import RESULTS, RUN, Run
from axv.pipeline.runtime.step import MODEL_SUFFIX
from axv.pipeline.runtime.summary import FINISHED, SUMMARY
from axv.skills.checking import PAPERS

WAITING = "waiting"
PREPARING = "preparing"
JUDGING = "judging"
STOPPED = "stopped"


class StatusError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Found:
    run: Run
    described: Mapping[str, Any]


def written_rows(path: Path) -> list[Any]:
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


def found_runs(folder: Path, stages: Sequence[str]) -> list[Found]:
    found: list[Found] = []
    for stage in stages:
        runs = folder / stage / RESULTS
        for label in folders_in(runs):
            for result in folders_in(label):
                described = json_of(result / RUN)
                if isinstance(described, dict) and "steps" in described:
                    found.append(Found(Run.at(folder, stage, label.name, result.name), cast("dict[str, Any]", described)))
    return found


def named_run(folder: Path, stages: Sequence[str], name: str, directory: Path | None = None) -> Found:
    if (found := run_in_folder(folder, stages, name, directory)) is not None:
        return found
    matching = [each for each in found_runs(folder, stages) if name.rstrip("/") in (each.run.name, f"{each.run.label}/{each.run.name}", each.run.full_name)]
    if not matching:
        searched = ", ".join(str(folder / stage / RESULTS) for stage in stages)
        raise StatusError(f"no run named {name} is in {searched}, and no folder of that name holds a run")
    if len(matching) > 1:
        raise StatusError(f"{len(matching)} runs are named {name}; name one of them in full: {', '.join(each.run.full_name for each in matching)}")
    return matching[0]


def run_in_folder(folder: Path, stages: Sequence[str], name: str, directory: Path | None) -> Found | None:
    path = ((directory or Path.cwd()) / name).resolve()
    if not (path / RUN).is_file():
        return None
    run = Run.of(path)
    if run.folder.resolve() != folder.resolve() or run.stage not in stages:
        where = ", ".join(str(folder / stage / RESULTS) for stage in stages)
        raise StatusError(f"{path} holds a run, but not one in {where}")
    described = json_of(path / RUN)
    if not isinstance(described, dict) or "steps" not in described:
        raise StatusError(f"{path / RUN} does not describe a run")
    return Found(Run.at(folder, run.stage, run.label, run.name), cast("dict[str, Any]", described))


def since(moment: str, now: datetime) -> float:
    return max(0.0, round((now - datetime.fromisoformat(moment)).total_seconds(), 1))


def modified(path: Path) -> datetime:
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def attempts_of(part: Run) -> list[Attempt]:
    return [Attempt(**row) for row in written_rows(part.result / ATTEMPTS_FILE)]


def given_up(attempts: Sequence[Attempt], invocation: int) -> list[str]:
    failing: dict[str, int] = {}
    for each in attempts:
        if each.invocation == invocation and not each.passed and not each.blocker and each.status not in (INTERRUPTED, LIMIT):
            failing[each.chunk] = failing.get(each.chunk, 0) + 1
    return sorted(chunk for chunk, count in failing.items() if count >= ATTEMPTS)


def events_of(log: Path) -> list[dict[str, Any]]:
    return [cast("dict[str, Any]", event) for event in written_rows(log) if isinstance(event, dict)]


def invocations_of(part: Run) -> list[dict[str, Any]]:
    found = json_of(part.result / INVOCATIONS_FILE)
    return cast("list[dict[str, Any]]", found) if isinstance(found, list) else []


def active_agent(log: Path, now: datetime, quiet_after: float) -> dict[str, Any]:
    chunk, number = logged_attempt(log)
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


def step_status(part: Run, begun: str | None, now: datetime, quiet_after: float) -> dict[str, Any]:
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
        "papers": len(written_rows(part.result / PAPERS)),
    }
    if current is None:
        return status
    if current["finished_at"] is None:
        status["state"] = STOPPED if begun is None else JUDGING
    else:
        status["state"] = current["ended"]
        summary = json_of(part.result / SUMMARY)
        if isinstance(summary, dict):
            status["counts"] = cast("dict[str, Any]", summary)["statistics"].get("counts")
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
        steps[step] = step_status(run.part(step), begun if running else None, now, quiet_after)
    if running:
        mark_preparing(described["steps"], steps)
    status: dict[str, Any] = {"run": run.name, "stage": run.stage, "label": run.label, "name": run.full_name, "running": running}
    if held is not None:
        status["pid"] = held.pid
    status |= {name: described[name] for name in ("date", "ids") if name in described}
    status |= {"papers": described["papers"], "model": models_text(described), "steps_run": described["steps"], "started_at": begun}
    status |= {"elapsed": since(begun, now) if running else None, "step": current_step(described["steps"], steps), "steps": steps}
    status |= {"cost_usd": round(sum(each["cost_usd"] for each in steps.values()), 6), "quiet_after": quiet_after}
    status["agents_at_work"] = sum(len(each.get("active", [])) for each in steps.values())
    return status


def models_text(described: Mapping[str, Any]) -> str:
    if "model" in described:
        return described["model"]
    chosen = {key.removesuffix(MODEL_SUFFIX): value for step in described["steps"] for key, value in described[step].items() if key.endswith(MODEL_SUFFIX)}
    return ", ".join(f"{model} for {name}" for name, model in chosen.items())


def mark_preparing(order: Sequence[str], steps: dict[str, dict[str, Any]]) -> None:
    for number, step in enumerate(order):
        if steps[step]["state"] != WAITING:
            continue
        if number == 0 or steps[order[number - 1]]["state"] == FINISHED:
            steps[step]["state"] = PREPARING
        return


def current_step(order: Sequence[str], steps: Mapping[str, Mapping[str, Any]]) -> str | None:
    return next((step for step in order if steps[step]["state"] in (JUDGING, PREPARING, STOPPED)), None)


def written_summary(found: Found) -> Mapping[str, Any] | None:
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
    return max(runs, key=last_written).run.full_name if runs else None
