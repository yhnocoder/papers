from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.progress_bar import ProgressBar
from rich.rule import Rule
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from axv.pipeline.runtime.phrases import counted, listed
from axv.pipeline.runtime.status.state import JUDGING, PREPARING, STOPPED, WAITING
from axv.pipeline.runtime.status.tables import INDENT, spaced
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.runtime.summary import FINISHED

BAR_WIDTH = 32
ENDED_TEXT = {
    "unfinished": "some chunks failed every attempt",
    "limit": "the agents reached their usage limit",
    "cannot_run": "the agents cannot run here",
    "interrupted": "interrupted",
}


def duration(seconds: float) -> str:
    whole = int(seconds)
    hours, rest = divmod(whole, 3600)
    minutes, left = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m"
    if minutes:
        return f"{minutes}m {left:02d}s"
    return f"{left}s"


def dollars(cost: float) -> str:
    return f"${cost:.2f}"


def asked_text(status: Mapping[str, Any]) -> str:
    if "date" in status and "ids" in status:
        return f"{status['date']} --ids {' '.join(status['ids'])}"
    return status["date"] if "date" in status else " ".join(status["ids"])


def papers_text(status: Mapping[str, Any]) -> str:
    if "date" in status and "ids" in status:
        return f"{counted(status['papers'], 'named paper')} of the batch of {status['date']}"
    if "date" in status:
        return f"batch of {status['date']}, {counted(status['papers'], 'paper')}"
    return counted(status["papers"], "named paper")


def run_panel(flow: Flow, status: Mapping[str, Any], *, watching: bool) -> RenderableType:
    parts: list[RenderableType] = [heading(status)]
    steps = [flow.step_named(name) for name in status["steps_run"]]
    parts += [step_part(step, status["steps"][step.name], steps, status["quiet_after"]) for step in steps]
    parts.append(footer(flow, status, watching=watching))
    return Group(*spaced(parts))


def heading(status: Mapping[str, Any]) -> Group:
    facts = [fact for fact in (papers_text(status), status["model"]) if fact]
    if status["running"]:
        title = Text.assemble(("Run ", "bold"), (status["name"], "bold cyan"))
        facts += [f"running {duration(status['elapsed'])}", f"process {status['pid']}"]
    else:
        title = Text.assemble(("Run ", "bold"), (status["name"], "bold cyan"), (" is not running, and it ended before it summed up", "bold yellow"))
    return Group(title, Text(" · ".join(facts), style="dim"))


def step_part(step: Step, part: Mapping[str, Any], steps: Sequence[Step], quiet_after: float) -> Group:
    state = part["state"]
    rule = Rule(Text(step.title, style="bold" if state in (JUDGING, PREPARING, STOPPED) else "dim"), align="left", style="dim")
    if state == WAITING:
        before = steps.index(step)
        waits = f"Waits for {steps[before - 1].title}" if before else "Not started"
        return Group(rule, Text(waits, style="dim"))
    if state == PREPARING:
        return Group(rule, Spinner("dots", Text(step.preparing), style="cyan"))
    parts: list[RenderableType] = [rule, bar_row(part, done=state not in (JUDGING, STOPPED))]
    if state == STOPPED:
        parts.append(Text("Its axv ended while the agents were at work", style="yellow"))
    elif state == JUDGING:
        parts += agent_rows(part["active"], quiet_after)
    else:
        parts.append(result_line(step, part))
    return Group(*parts)


def bar_row(part: Mapping[str, Any], *, done: bool) -> Table:
    style = "dim" if done else ""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(width=BAR_WIDTH)
    grid.add_column(no_wrap=True)
    grid.add_column(no_wrap=True, justify="right")
    bar = ProgressBar(
        total=max(part["chunks"], 1),
        completed=part["passed"],
        width=BAR_WIDTH,
        complete_style="grey50" if done else "cyan",
        finished_style="grey50" if done else "green",
    )
    counts = Text.assemble((f"{part['passed']} of {counted(part['chunks'], 'chunk')} passed", style))
    if part["failed"]:
        counts.append(f", {part['failed']} failed", style="dim red" if done else "red")
    grid.add_row(bar, counts, Text(dollars(part["cost_usd"]), style=style or "bold"))
    return grid


def result_line(step: Step, part: Mapping[str, Any]) -> Text:
    if part["state"] != FINISHED:
        return Text(f"Ended: {ENDED_TEXT.get(part['state'], part['state'])}", style="yellow")
    return Text(step.ended(part.get("counts") or {}, part["papers"]) or "Finished", style="dim")


def agent_rows(agents: Sequence[Mapping[str, Any]], quiet_after: float) -> list[RenderableType]:
    if not agents:
        return []
    grid = Table.grid(padding=(0, 2), expand=True)
    for justify in ("left", "left", "right", "left"):
        grid.add_column(no_wrap=True, justify=justify)
    grid.add_column(no_wrap=True, overflow="ellipsis", ratio=1)
    for agent in agents:
        if agent["quiet"]:
            quiet = Text(f"⚠ quiet {duration(agent['quiet_seconds'])}", style="bold yellow")
        else:
            quiet = Text(f"last event {duration(agent['quiet_seconds'])} ago", style="dim")
        tool = Text(agent["tool"] or "no tool used yet", style="" if agent["tool_running"] else "dim")
        grid.add_row(Text(agent["chunk"], style="bold"), f"attempt {agent['attempt']}", duration(agent["seconds"]), quiet, tool)
    shown: list[RenderableType] = [Padding(grid, INDENT)]
    if any(agent["quiet"] for agent in agents):
        shown.append(Padding(Text(f"⚠ quiet: no event from the agent for {duration(quiet_after)} or more", style="yellow"), INDENT))
    return shown


def footer(flow: Flow, status: Mapping[str, Any], *, watching: bool) -> Group:
    steps: Sequence[str] = status["steps_run"]
    each = ", ".join(f"{flow.step_named(step).title} {dollars(status['steps'][step]['cost_usd'])}" for step in steps)
    cost = Text.assemble(("Cost so far: ", ""), (dollars(status["cost_usd"]), "bold"), f" ({each})" if len(steps) > 1 else "")
    lines: list[Text] = [cost]
    if status["agents_at_work"]:
        at_work = counted(status["agents_at_work"], "agent")
        lines.append(Text(f"Not counted yet: the cost of {at_work} at work, known only when an agent ends", style="dim"))
    if not status["running"]:
        asked = asked_text(status)
        if command := flow.command_of(steps):
            lines.append(Text(f"To go on with it: {command} {asked} --resume {status['run']}", style="yellow"))
    elif watching:
        lines.append(Text("Ctrl-C stops watching; the run goes on", style="dim"))
    else:
        lines.append(Text(f"axv status {status['name']} --watch follows it until it ends", style="dim"))
    return Group(*lines)


def runs_table(flow: Flow, found: Mapping[str, Any]) -> RenderableType:
    running: list[Mapping[str, Any]] = found["running"]
    if not running:
        lines = [Text(f"No run of {listed(flow.stages, 'or')} is at work.", style="bold")]
        if found["last_ended"]:
            lines.append(Text.assemble("The last to end: ", (found["last_ended"], "cyan"), f"; axv status {found['last_ended']} shows its summary"))
        return Group(*lines)
    table = Table(box=None, padding=(0, 2, 0, 0), header_style="dim")
    for column in ("run", "papers", "step", "chunks"):
        table.add_column(column, no_wrap=True)
    for column in ("running", "cost"):
        table.add_column(column, justify="right", no_wrap=True)
    for status in running:
        cells = (papers_cell(status), step_cell(flow, status), chunks_cell(status), duration(status["elapsed"]), dollars(status["cost_usd"]))
        table.add_row(Text(status["name"], style="cyan"), *cells)
    title = Text(f"Runs of {listed(flow.stages, 'and')} at work: {len(running)}", style="bold")
    return Group(title, Text(""), table, Text(""), Text("axv status RUN shows one of them; add --watch to follow it", style="dim"))


def papers_cell(status: Mapping[str, Any]) -> str:
    return status.get("date", counted(status["papers"], "paper"))


def step_cell(flow: Flow, status: Mapping[str, Any]) -> Text:
    step = status["step"]
    if step is None:
        return Text("summing up", style="dim")
    if status["steps"][step]["state"] == PREPARING:
        return Text.assemble(flow.step_named(step).title, (" preparing", "dim"))
    return Text(flow.step_named(step).title)


def chunks_cell(status: Mapping[str, Any]) -> Text:
    step = status["step"]
    if step is None:
        return Text("")
    part = status["steps"][step]
    shown = Text(f"{part['passed']}/{part['chunks']} passed")
    if part["failed"]:
        shown.append(f", {part['failed']} failed", style="red")
    if quiet := sum(agent["quiet"] for agent in part.get("active", [])):
        shown.append(f", {quiet} quiet", style="yellow")
    return shown
