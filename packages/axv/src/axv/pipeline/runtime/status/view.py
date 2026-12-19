from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.runs import located
from axv.pipeline.runtime.status.tables import INDENT, counts_table, spaced
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.runtime.summary import NOT_STARTED, PASSED, SUMMARY


def readable(flow: Flow, folder: Path, summary: Mapping[str, Any]) -> RenderableType:
    steps = [flow.step_named(name) for name in summary["steps"]]
    parts: list[RenderableType] = [heading(summary)]
    if summary.get("withdrawn"):
        parts.append(withdrawn_table(summary["withdrawn"]))
    if "expectations" in summary:
        parts.append(expectations_part(flow, summary["expectations"]))
    parts += [
        Group(Rule(Text(step.title, style="bold"), align="left", style="dim"), *spaced(step_parts(step, summary[step.name], steps, folder))) for step in steps
    ]
    parts.append(cost_line(summary, steps))
    parts.append(Text.assemble("Results: ", (str(located(summary["result"], folder)), "cyan")))
    return Group(*spaced(parts))


def heading(summary: Mapping[str, Any]) -> Text:
    if summary["complete"]:
        return Text(f"Run {summary['run']}: every step judged all its papers", style="bold green")
    return Text(f"Run {summary['run']} is incomplete", style="bold yellow")


def step_parts(step: Step, part: Mapping[str, Any], steps: Sequence[Step], folder: Path) -> list[RenderableType]:
    if part["ended"] == NOT_STARTED:
        before = steps[steps.index(step) - 1].title
        return [Text(f"Not started, since {before} is unfinished", style="yellow")]
    statistics = part["statistics"]
    counts = statistics.get("counts", {})
    if counts.keys() >= step.counts:
        judged = counts["judged"]
        if part["complete"]:
            opening = Text(f"Judged all {counted(judged, 'paper')}", style="green")
        else:
            opening = Text(f"Judged {judged} of {counted(part['papers'], 'paper')}, so the step is incomplete", style="yellow")
        parts: list[RenderableType] = [opening, *step.shown(statistics, folder)]
    else:
        parts = [Text(f"Summed up by an earlier axv, so its statistics are shown only in {located(part['result'], folder) / SUMMARY}", style="yellow")]
    if unfinished := {name: state for name, state in part["states"].items() if state != PASSED}:
        parts.append(counts_table("Unfinished chunks", unfinished, style="red"))
    if cannot := part.get("cannot_run"):
        parts.append(cannot_run_part(cannot))
    return parts


def cannot_run_part(cannot: Mapping[str, str]) -> Group:
    reason = Text.assemble(("The agents cannot run ", "bold yellow"), (f"({cannot['blocker'].replace('_', ' ')})", "yellow"), ": ", cannot["detail"])
    return Group(reason, Padding(Text(cannot["fix"], overflow="fold"), INDENT))


def withdrawn_table(rows: list[Mapping[str, str]]) -> Group:
    table = Table(box=None, padding=(0, 2, 0, 2), show_header=False)
    table.add_column(no_wrap=True)
    table.add_column(style="dim")
    for row in rows:
        table.add_row(row["id"], row["title"])
    return Group(Text(f"Left out, as withdrawn: {counted(len(rows), 'paper')}", style="bold"), table)


def expectations_part(flow: Flow, compared: Mapping[str, Any]) -> Group:
    checked = compared["papers"]
    matched = compared["as_expected"]
    style = "bold green" if matched == checked else "bold red"
    parts: list[RenderableType] = [Text.assemble(("Expectations: ", "bold"), (f"{matched} of {checked} as expected", style))]
    parts += [Padding(missed_paper(flow, row), INDENT) for row in compared["not_as_expected"]]
    if compared["unjudged"]:
        parts.append(Text(f"  Not judged, so not compared: {', '.join(compared['unjudged'])}", style="yellow"))
    return Group(*parts)


def missed_paper(flow: Flow, row: Mapping[str, Any]) -> Table:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    grid.add_row(row["id"], row["title"])
    grid.add_row("", Text.assemble("expected ", (row["expected"], "green"), ", judged ", (row["judged"], "red"), f" in {flow.step_named(row['step']).title}"))
    grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    if row["note"]:
        grid.add_row("", Text(row["note"], style="dim italic", overflow="fold"))
    return grid


def cost_line(summary: Mapping[str, Any], steps: Sequence[Step]) -> Text:
    usage = summary["usage"]
    each = [f"{step.title} ${summary[step.name]['usage']['cost_usd']:.2f}" for step in steps if "usage" in summary[step.name]]
    split = f" ({', '.join(each)})" if len(steps) > 1 and each else ""
    return Text(f"Cost: ${usage['cost_usd']:.2f}{split}, {tokens(usage)}")


def tokens(usage: Mapping[str, float]) -> str:
    parts = [f"{usage['input_tokens'] + usage['cache_read_tokens'] + usage['cache_write_tokens']:,.0f} tokens in", f"{usage['output_tokens']:,.0f} out"]
    return ", ".join(parts)
