from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from axv.recall import abstract, curate, main_text
from axv.recall.abstract import INTERESTS
from axv.recall.abstract import LABELS as INTEREST_LABELS
from axv.recall.main_text import CANDIDATE
from axv.recall.sessions import counted
from axv.recall.skill import ABSTRACT, CURATE, MAIN_TEXT, title_of
from axv.recall.summary import NOT_STARTED, PASSED, SUMMARY
from axv.recall.tiers import INTERESTED, LABELS, MAIN_TEXT_TIERS, TIERS

INDENT = (0, 0, 0, 2)
COUNTED = {
    ABSTRACT: abstract.statistics([], {})["counts"].keys(),
    MAIN_TEXT: main_text.statistics([], [])["counts"].keys(),
    CURATE: curate.statistics([], [], [])["counts"].keys(),
}


def readable(summary: Mapping[str, Any]) -> RenderableType:
    steps: list[str] = summary["steps"]
    parts: list[RenderableType] = [heading(summary)]
    if summary.get("withdrawn"):
        parts.append(withdrawn_table(summary["withdrawn"]))
    if "expectations" in summary:
        parts.append(expectations_part(summary["expectations"]))
    parts += [Group(Rule(Text(title_of(step), style="bold"), align="left", style="dim"), *spaced(step_parts(step, summary[step], steps))) for step in steps]
    parts.append(cost_line(summary, steps))
    parts.append(Text.assemble("Results: ", (summary["result"], "cyan")))
    return Group(*spaced(parts))


def heading(summary: Mapping[str, Any]) -> Text:
    if summary["complete"]:
        return Text(f"Run {summary['run']}: every step judged all its papers", style="bold green")
    return Text(f"Run {summary['run']} is incomplete", style="bold yellow")


def step_parts(step: str, part: Mapping[str, Any], steps: Sequence[str]) -> list[RenderableType]:
    if part["ended"] == NOT_STARTED:
        before = title_of(steps[steps.index(step) - 1])
        return [Text(f"Not started, since {before} is unfinished", style="yellow")]
    statistics = part["statistics"]
    counts = statistics.get("counts", {})
    if step in COUNTED and counts.keys() >= COUNTED[step]:
        judged = counts["judged"]
        if part["complete"]:
            opening = Text(f"Judged all {counted(judged, 'paper')}", style="green")
        else:
            opening = Text(f"Judged {judged} of {counted(part['papers'], 'paper')}, so the step is incomplete", style="yellow")
        parts: list[RenderableType] = [opening, *SHOWN[step](statistics)]
    else:
        parts = [Text(f"Summed up by an earlier axv, so its statistics are shown only in {part['result']}/{SUMMARY}", style="yellow")]
    if unfinished := {name: state for name, state in part["states"].items() if state != PASSED}:
        parts.append(counts_table("Unfinished chunks", unfinished, style="red"))
    if cannot := part.get("cannot_run"):
        parts.append(cannot_run_part(cannot))
    return parts


def cannot_run_part(cannot: Mapping[str, str]) -> Group:
    reason = Text.assemble(("The agents cannot run ", "bold yellow"), (f"({cannot['blocker'].replace('_', ' ')})", "yellow"), ": ", cannot["detail"])
    return Group(reason, Padding(Text(cannot["fix"], overflow="fold"), INDENT))


def abstract_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    counts = statistics["counts"]
    judged = counts["judged"]
    if not judged:
        return []
    parts: list[RenderableType] = [
        Text.assemble("Enters Main text: ", (f"{counts['enters_main_text']} of {judged}", "bold"), f" ({counts['enters_main_text_rate']:.0%})"),
        counts_table("Judgments", {INTEREST_LABELS[interest]: counts["by_interest"][interest] for interest in INTERESTS}),
    ]
    parts += [
        counts_table(title, counts[key])
        for title, key in (("Want, by direction", "want_by_direction"), ("Unsure, by reason", "unsure_by_reason"), ("No, by reason", "no_by_reason"))
        if counts[key]
    ]
    if statistics["cannot_judge"]:
        parts.append(papers_table("Cannot judge", statistics["cannot_judge"], "reason"))
    return parts


def main_text_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = []
    if counts["judged"]:
        parts.append(counts_table("Tiers", {LABELS[tier]: counts["by_tier"][tier] for tier in MAIN_TEXT_TIERS}))
        interested = counted(counts["by_tier"][INTERESTED], "Interested paper")
        parts.append(Text.assemble("Enters Curate: ", (interested, "bold"), f", {counts['featured_candidates']} of them Featured candidates"))
        parts += [
            counts_table(title, counts[key])
            for title, key in (
                ("In scope, by direction", "in_scope_by_direction"),
                ("Interested, by reason", "interested_by_reason"),
                ("Out, by reason", "out_by_reason"),
            )
            if counts[key]
        ]
        parts += [
            summed_up(title, statistics[key])
            for title, key in (("Interested papers", "interested_papers"), ("Cannot judge, so they are Related", "cannot_judge"))
            if statistics[key]
        ]
    if statistics["without_text"]:
        parts.append(papers_table("No main text, so not judged", statistics["without_text"], "missing", style="yellow"))
    return parts


def curate_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    counts = statistics["counts"]
    review, pick = counts["review"], counts["pick"]
    reviewed = ", ".join(f"{count} {LABELS[tier]}" for tier, count in review["by_tier"].items())
    parts: list[RenderableType] = [
        counts_table("Final tiers", {LABELS[tier]: counts["by_tier"][tier] for tier in TIERS}),
        Text.assemble("Reviewed ", (counted(review["candidates"], "Featured candidate"), "bold"), f": {reviewed}" if review["candidates"] else ""),
        Text.assemble("Looked over ", (f"{counted(pick['looked_over'], 'other Interested paper')}", "bold"), f": picked {pick['picked']} as Featured"),
    ]
    parts += [
        summed_up(title, statistics[key])
        for title, key in (("Featured papers", "featured_papers"), ("Candidates that review put in Related", "demoted_candidates"))
        if statistics[key]
    ]
    return parts


SHOWN = {ABSTRACT: abstract_parts, MAIN_TEXT: main_text_parts, CURATE: curate_parts}


def summed_up(title: str, rows: Sequence[Mapping[str, Any]]) -> Group:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    for row in rows:
        decided = [f"by {row['decided_by']}"] if "decided_by" in row else []
        marks = [*(["featured candidate"] if row.get(CANDIDATE) else []), *decided, *row.get("directions", []), *filter(None, [row.get("reason")])]
        grid.add_row(row["id"], Text.assemble(row["title"], ("  " + " · ".join(marks), "dim")))
        grid.add_row("", Text(row["summary"], overflow="fold"))
        grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    return Group(Text(title, style="bold"), Padding(grid, INDENT))


def counts_table(title: str, counts: Mapping[str, object], style: str = "") -> Group:
    table = Table(show_header=False, box=None, padding=(0, 2, 0, 2))
    table.add_column(style=style)
    table.add_column(justify="right")
    for name, count in counts.items():
        table.add_row(name, str(count))
    return Group(Text(title, style="bold"), table)


def papers_table(title: str, rows: Sequence[Mapping[str, str]], detail: str, style: str = "bold") -> Group:
    table = Table(box=None, padding=(0, 2, 0, 2))
    for column in ("id", "title", detail):
        table.add_column(column, overflow="fold")
    for row in rows:
        table.add_row(row["id"], row["title"], row[detail])
    return Group(Text(title, style=style), table)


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
    parts += [Padding(missed_paper(row), INDENT) for row in compared["not_as_expected"]]
    if compared["unjudged"]:
        parts.append(Text(f"  Not judged, so not compared: {', '.join(compared['unjudged'])}", style="yellow"))
    return Group(*parts)


def missed_paper(row: Mapping[str, Any]) -> Table:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    grid.add_row(row["id"], row["title"])
    grid.add_row("", Text.assemble("expected ", (row["expected"], "green"), ", judged ", (row["judged"], "red"), f" in {title_of(row['step'])}"))
    grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    if row["note"]:
        grid.add_row("", Text(row["note"], style="dim italic", overflow="fold"))
    return grid


def cost_line(summary: Mapping[str, Any], steps: Sequence[str]) -> Text:
    usage = summary["usage"]
    each = [f"{title_of(step)} ${summary[step]['usage']['cost_usd']:.2f}" for step in steps if "usage" in summary[step]]
    split = f" ({', '.join(each)})" if len(steps) > 1 and each else ""
    return Text(f"Cost: ${usage['cost_usd']:.2f}{split}, {tokens(usage)}")


def tokens(usage: Mapping[str, float]) -> str:
    parts = [f"{usage['input_tokens'] + usage['cache_read_tokens'] + usage['cache_write_tokens']:,.0f} tokens in", f"{usage['output_tokens']:,.0f} out"]
    return ", ".join(parts)


def spaced(parts: list[RenderableType]) -> list[RenderableType]:
    return [each for part in parts for each in (part, Text(""))][:-1]
