from collections.abc import Mapping
from pathlib import Path
from typing import Any

from rich.console import Group, RenderableType
from rich.table import Table
from rich.text import Text

from axv.pipeline.runtime.agents.lock import holder
from axv.pipeline.runtime.results import PUBLISHED, day_label, finished, latest_whole
from axv.pipeline.runtime.runs import RESULTS, RUN, Run, read_json
from axv.pipeline.runtime.step import Flow, Step

DONE = "done"
AT_WORK = "at work"
STOPPED = "stopped"
NOT_RUN = "not run"
STYLES = {DONE: "green", AT_WORK: "cyan", STOPPED: "yellow", NOT_RUN: "dim"}


def runs_of(folder: Path, step: Step, date: str) -> list[Run]:
    runs = folder / step.stage / RESULTS / day_label(date)
    held = sorted(each for each in runs.iterdir() if (each / RUN).is_file()) if runs.is_dir() else []
    return [Run.of(each) for each in held if step.name in read_json(each / RUN).get("steps", [])]


def published_as(result: Path, step: Step) -> str | None:
    kept = result / step.name / PUBLISHED
    return str(read_json(kept)["run"]) if kept.is_file() else None


def step_status(folder: Path, step: Step, date: str) -> dict[str, Any]:
    runs = runs_of(folder, step, date)
    current = latest_whole(folder, step, date)
    at_work = [run.full_name for run in runs if holder(run) is not None]
    later = [run for run in runs if (current is None or run.name > current.name) and not finished(run.result, step) and holder(run) is None]
    state = AT_WORK if at_work else DONE if current is not None else STOPPED if later else NOT_RUN
    return {
        "state": state,
        "current": None if current is None else Run.of(current).full_name,
        "published": current is not None and published_as(current, step) == current.name,
        "at_work": at_work,
        "stopped": later[-1].full_name if later else None,
        "runs": len(runs),
    }


def day_status(flow: Flow, folder: Path, date: str) -> dict[str, Any]:
    return {"date": date, "steps": {name: step_status(folder, step, date) for name, step in flow.steps.items()}}


def day_view(flow: Flow, status: Mapping[str, Any]) -> RenderableType:
    table = Table(box=None, padding=(0, 2, 0, 0), header_style="dim")
    for column in ("step", "state", "current result", "published"):
        table.add_column(column, no_wrap=True)
    notes: list[Text] = []
    for name, held in status["steps"].items():
        title = flow.step_named(name).title
        current = held["current"] or ""
        published = ("yes" if held["published"] else "no") if held["current"] else ""
        table.add_row(title, Text(held["state"], style=STYLES[held["state"]]), Text(current, style="cyan"), published)
        notes += [Text(f"{title}: {run} is at work; axv status {run} --watch follows it", style="dim") for run in held["at_work"]]
        if held["stopped"]:
            stage = held["stopped"].split("/")[0]
            notes.append(Text(f"{title}: {held['stopped']} stopped before it finished; axv {stage} --resume {held['stopped']} goes on with it", style="yellow"))
    heading = Text(f"The day {status['date']} on this machine", style="bold")
    footer = Text("published: whether this machine published the current result, or pulled it from the bucket", style="dim")
    return Group(heading, Text(""), table, *([Text(""), *notes] if notes else []), Text(""), footer)
