from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.progress_bar import ProgressBar
from rich.rule import Rule
from rich.spinner import Spinner
from rich.table import Table
from rich.text import Text

from axv.recall.sessions import counted
from axv.recall.skill import ABSTRACT, CURATE, MAIN_TEXT, command_of, title_of
from axv.recall.status import JUDGING, PREPARING, STOPPED, WAITING
from axv.recall.summary import FINISHED
from axv.recall.tiers import INTERESTED, LABELS
from axv.recall.view import INDENT, spaced

BAR_WIDTH = 32
PREPARING_TEXT = {
    ABSTRACT: "Writing the chunks",
    MAIN_TEXT: "Obtaining the main texts and writing the chunks",
    CURATE: "Copying the main texts and writing the chunks",
}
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


def papers_text(status: Mapping[str, Any]) -> str:
    if "date" in status:
        return f"batch of {status['date']}, {counted(status['papers'], 'paper')}"
    return counted(status["papers"], "named paper")


def run_panel(status: Mapping[str, Any], *, watching: bool) -> RenderableType:
    parts: list[RenderableType] = [heading(status)]
    parts += [step_part(step, status["steps"][step], status["steps_run"], status["quiet_after"]) for step in status["steps_run"]]
    parts.append(footer(status, watching=watching))
    return Group(*spaced(parts))


def heading(status: Mapping[str, Any]) -> Group:
    facts = [papers_text(status), status["model"]]
    if status["running"]:
        title = Text.assemble(("Run ", "bold"), (status["name"], "bold cyan"))
        facts += [f"running {duration(status['elapsed'])}", f"process {status['pid']}"]
    else:
        title = Text.assemble(("Run ", "bold"), (status["name"], "bold cyan"), (" is not running, and it ended before it summed up", "bold yellow"))
    return Group(title, Text(" · ".join(facts), style="dim"))


def step_part(step: str, part: Mapping[str, Any], steps: Sequence[str], quiet_after: float) -> Group:
    state = part["state"]
    rule = Rule(Text(title_of(step), style="bold" if state in (JUDGING, PREPARING, STOPPED) else "dim"), align="left", style="dim")
    if state == WAITING:
        before = steps.index(step)
        waits = f"Waits for {title_of(steps[before - 1])}" if before else "Not started"
        return Group(rule, Text(waits, style="dim"))
    if state == PREPARING:
        return Group(rule, Spinner("dots", Text(PREPARING_TEXT[step]), style="cyan"))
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


def result_line(step: str, part: Mapping[str, Any]) -> Text:
    if part["state"] != FINISHED:
        return Text(f"Ended: {ENDED_TEXT.get(part['state'], part['state'])}", style="yellow")
    counts: Mapping[str, Any] = part.get("counts") or {}
    tiers: Mapping[str, int] = counts.get("by_tier") or {}
    if step == ABSTRACT and "enters_main_text" in counts:
        return Text(f"{counts['enters_main_text']} of {part['papers']} enter Main text", style="dim")
    if step == MAIN_TEXT and INTERESTED in tiers:
        return Text(f"{tiers[INTERESTED]} of {part['papers']} are Interested and enter Curate", style="dim")
    if step == CURATE and tiers:
        return Text(", ".join(f"{count} {LABELS[tier]}" for tier, count in tiers.items()), style="dim")
    return Text("Finished", style="dim")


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


def footer(status: Mapping[str, Any], *, watching: bool) -> Group:
    steps: Sequence[str] = status["steps_run"]
    each = ", ".join(f"{title_of(step)} {dollars(status['steps'][step]['cost_usd'])}" for step in steps)
    cost = Text.assemble(("Cost so far: ", ""), (dollars(status["cost_usd"]), "bold"), f" ({each})" if len(steps) > 1 else "")
    lines: list[Text] = [cost]
    if status["agents_at_work"]:
        at_work = counted(status["agents_at_work"], "agent")
        lines.append(Text(f"Not counted yet: the cost of {at_work} at work, known only when an agent ends", style="dim"))
    if not status["running"]:
        asked = status["date"] if "date" in status else " ".join(status["ids"])
        if command := command_of(steps):
            lines.append(Text(f"To go on with it: {command} {asked} --resume {status['run']}", style="yellow"))
    elif watching:
        lines.append(Text("Ctrl-C stops watching; the run goes on", style="dim"))
    else:
        lines.append(Text(f"axv recall status {status['name']} --watch follows it until it ends", style="dim"))
    return Group(*lines)


def runs_table(listed: Mapping[str, Any]) -> RenderableType:
    running: list[Mapping[str, Any]] = listed["running"]
    if not running:
        lines = [Text("No run of recall or curate is at work.", style="bold")]
        if listed["last_ended"]:
            lines.append(Text.assemble("The last to end: ", (listed["last_ended"], "cyan"), f"; axv recall status {listed['last_ended']} shows its summary"))
        return Group(*lines)
    table = Table(box=None, padding=(0, 2, 0, 0), header_style="dim")
    for column in ("run", "papers", "step", "chunks"):
        table.add_column(column, no_wrap=True)
    for column in ("running", "cost"):
        table.add_column(column, justify="right", no_wrap=True)
    for status in running:
        cells = (papers_cell(status), step_cell(status), chunks_cell(status), duration(status["elapsed"]), dollars(status["cost_usd"]))
        table.add_row(Text(status["name"], style="cyan"), *cells)
    title = Text(f"Runs of recall and curate at work: {len(running)}", style="bold")
    return Group(title, Text(""), table, Text(""), Text("axv recall status RUN shows one of them; add --watch to follow it", style="dim"))


def papers_cell(status: Mapping[str, Any]) -> str:
    return status.get("date", counted(status["papers"], "paper"))


def step_cell(status: Mapping[str, Any]) -> Text:
    step = status["step"]
    if step is None:
        return Text("summing up", style="dim")
    if status["steps"][step]["state"] == PREPARING:
        return Text.assemble(title_of(step), (" preparing", "dim"))
    return Text(title_of(step))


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
