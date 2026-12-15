from collections.abc import Mapping
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.table import Table
from rich.text import Text

from axv.recall.sessions import counted
from axv.recall.summary import INTERESTS, PASSED

LABELS = {"want": "want", "unsure": "unsure", "cannot_judge": "cannot judge", "no": "no"}


def readable(summary: Mapping[str, Any]) -> RenderableType:
    statistics = summary["statistics"]
    papers = statistics["papers"]
    parts: list[RenderableType] = [heading(summary)]
    if summary.get("withdrawn"):
        parts.append(withdrawn_table(summary["withdrawn"]))
    if "expectations" in summary:
        parts.append(expectations_part(summary["expectations"]))
    if papers:
        rate = statistics["enters_ranking_rate"]
        parts.append(Text.assemble("Enters Ranking: ", (f"{statistics['enters_ranking']} of {papers}", "bold"), f" ({rate:.0%})"))
        parts.append(counts_table("Judgments", {LABELS[interest]: statistics["counts"][interest] for interest in INTERESTS}))
        parts += [
            counts_table(title, statistics[key])
            for title, key in (("Want, by direction", "want_by_direction"), ("Unsure, by reason", "unsure_by_reason"), ("No, by reason", "no_by_reason"))
            if statistics[key]
        ]
        if statistics["cannot_judge"]:
            parts.append(cannot_judge_table(statistics["cannot_judge"]))
    if unfinished := {name: state for name, state in summary["states"].items() if state != PASSED}:
        parts.append(counts_table("Unfinished chunks", unfinished, style="red"))
    parts.append(Text(f"Cost: ${summary['usage']['cost_usd']:.2f}, {tokens(summary['usage'])}"))
    parts.append(Text.assemble("Results: ", (summary["result"], "cyan")))
    return Group(*spaced(parts))


def heading(summary: Mapping[str, Any]) -> Text:
    judged = summary["statistics"]["papers"]
    if summary["complete"]:
        return Text(f"Run {summary['run']}: judged all {counted(judged, 'paper')}", style="bold green")
    return Text(f"Run {summary['run']}: judged {judged} of {counted(summary['papers'], 'paper')}, so it is incomplete", style="bold yellow")


def counts_table(title: str, counts: Mapping[str, object], style: str = "") -> Group:
    table = Table(show_header=False, box=None, padding=(0, 2, 0, 2))
    table.add_column(style=style)
    table.add_column(justify="right")
    for name, count in counts.items():
        table.add_row(name, str(count))
    return Group(Text(title, style="bold"), table)


def cannot_judge_table(rows: list[Mapping[str, str]]) -> Group:
    table = Table(box=None, padding=(0, 2, 0, 2))
    for column in ("id", "title", "reason"):
        table.add_column(column)
    for row in rows:
        table.add_row(row["id"], row["title"], row["reason"])
    return Group(Text("Cannot judge", style="bold"), table)


def withdrawn_table(rows: list[Mapping[str, str]]) -> Group:
    table = Table(box=None, padding=(0, 2, 0, 2), show_header=False)
    table.add_column(no_wrap=True)
    table.add_column(style="dim")
    for row in rows:
        table.add_row(row["id"], row["title"])
    return Group(Text(f"Left out, as withdrawn: {counted(len(rows), 'paper')}", style="bold"), table)


def expectations_part(compared: Mapping[str, Any]) -> Group:
    checked = compared["papers"]
    matched = compared["as_expected"]
    style = "bold green" if matched == checked else "bold red"
    parts: list[RenderableType] = [Text.assemble(("Expectations: ", "bold"), (f"{matched} of {checked} as expected", style))]
    parts += [Padding(missed_paper(row), (0, 0, 0, 2)) for row in compared["not_as_expected"]]
    if compared["unjudged"]:
        parts.append(Text(f"  Not judged, so not compared: {', '.join(compared['unjudged'])}", style="yellow"))
    return Group(*parts)


def missed_paper(row: Mapping[str, Any]) -> Table:
    judged = " · ".join([LABELS[row["interest"]], *filter(None, [row["reason"]]), *row["directions"]])
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    grid.add_row(row["id"], row["title"])
    grid.add_row("", Text.assemble("expected ", (row["expected"], "green"), ", judged ", (judged, "red")))
    grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    if row["question"]:
        grid.add_row("", Text(row["question"], style="dim italic", overflow="fold"))
    return grid


def tokens(usage: Mapping[str, float]) -> str:
    parts = [f"{usage['input_tokens'] + usage['cache_read_tokens'] + usage['cache_write_tokens']:,.0f} tokens in", f"{usage['output_tokens']:,.0f} out"]
    return ", ".join(parts)


def spaced(parts: list[RenderableType]) -> list[RenderableType]:
    return [each for part in parts for each in (part, Text(""))][:-1]
