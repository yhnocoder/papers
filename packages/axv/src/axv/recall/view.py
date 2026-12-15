from collections.abc import Mapping, Sequence
from typing import Any

from rich.console import Group, RenderableType
from rich.padding import Padding
from rich.rule import Rule
from rich.table import Table
from rich.text import Text

from axv.recall.abstract import INTERESTS
from axv.recall.abstract import LABELS as INTEREST_LABELS
from axv.recall.main_text import CANDIDATE
from axv.recall.sessions import counted
from axv.recall.skill import ABSTRACT, MAIN_TEXT, TITLES
from axv.recall.summary import NOT_STARTED, PASSED, SUMMARY
from axv.recall.tiers import LABELS, MAIN_TEXT_TIERS, TIERS

INDENT = (0, 0, 0, 2)


def readable(summary: Mapping[str, Any]) -> RenderableType:
    steps: list[str] = summary["steps"]
    parts: list[RenderableType] = [heading(summary)]
    if summary.get("withdrawn"):
        parts.append(withdrawn_table(summary["withdrawn"]))
    if "expectations" in summary:
        parts.append(expectations_part(summary["expectations"]))
    parts += [Group(Rule(Text(TITLES[step], style="bold"), align="left", style="dim"), *spaced(step_parts(step, summary[step], steps))) for step in steps]
    parts.append(cost_line(summary, steps))
    parts.append(Text.assemble("Results: ", (summary["result"], "cyan")))
    return Group(*spaced(parts))


def heading(summary: Mapping[str, Any]) -> Text:
    if summary["complete"]:
        return Text(f"Run {summary['run']}: every step judged all its papers", style="bold green")
    return Text(f"Run {summary['run']} is incomplete", style="bold yellow")


def step_parts(step: str, part: Mapping[str, Any], steps: Sequence[str]) -> list[RenderableType]:
    if part["ended"] == NOT_STARTED:
        before = TITLES[steps[steps.index(step) - 1]]
        return [Text(f"Not started, since {before} is unfinished", style="yellow")]
    statistics = part["statistics"]
    judged = statistics["papers"]
    if part["complete"]:
        opening = Text(f"Judged all {counted(judged, 'paper')}", style="green")
    else:
        opening = Text(f"Judged {judged} of {counted(part['papers'], 'paper')}, so the step is incomplete", style="yellow")
    shown = {ABSTRACT: abstract_parts, MAIN_TEXT: main_text_parts}.get(step, featured_parts)
    parts = [opening, *shown(statistics)]
    if unfinished := {name: state for name, state in part["states"].items() if state != PASSED}:
        parts.append(counts_table("Unfinished chunks", unfinished, style="red"))
    if cannot := part.get("cannot_run"):
        parts.append(cannot_run_part(cannot))
    return parts


def cannot_run_part(cannot: Mapping[str, str]) -> Group:
    reason = Text.assemble(("The agents cannot run ", "bold yellow"), (f"({cannot['blocker'].replace('_', ' ')})", "yellow"), ": ", cannot["detail"])
    return Group(reason, Padding(Text(cannot["fix"], overflow="fold"), INDENT))


def abstract_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    papers = statistics["papers"]
    if not papers:
        return []
    rate = statistics["enters_main_text_rate"]
    parts: list[RenderableType] = [
        Text.assemble("Enters Main text: ", (f"{statistics['enters_main_text']} of {papers}", "bold"), f" ({rate:.0%})"),
        counts_table("Judgments", {INTEREST_LABELS[interest]: statistics["counts"][interest] for interest in INTERESTS}),
    ]
    parts += [
        counts_table(title, statistics[key])
        for title, key in (("Want, by direction", "want_by_direction"), ("Unsure, by reason", "unsure_by_reason"), ("No, by reason", "no_by_reason"))
        if statistics[key]
    ]
    if statistics["cannot_judge"]:
        parts.append(papers_table("Cannot judge", statistics["cannot_judge"], "reason"))
    return parts


def main_text_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    if "featured_candidates" not in statistics:
        return [Text(f"Judged before Main text gave tiers, so its verdicts are shown only in {SUMMARY}", style="yellow")]
    papers = statistics["papers"]
    parts: list[RenderableType] = []
    if papers:
        parts.append(counts_table("Tiers", {LABELS[tier]: statistics["counts"][tier] for tier in MAIN_TEXT_TIERS}))
        candidates = statistics["featured_candidates"]
        parts.append(Text.assemble("Featured candidates: ", (str(candidates), "bold"), f"; Featured reads {counted(statistics['enters_featured'], 'paper')}"))
        parts += [
            counts_table(title, statistics[key])
            for title, key in (
                ("Related or above, by direction", "related_or_above_by_direction"),
                ("Noted, by reason", "noted_by_reason"),
                ("Out, by reason", "out_by_reason"),
            )
            if statistics[key]
        ]
        parts += [
            summed_up(title, statistics[key])
            for title, key in (
                ("Interested papers", "interested_papers"),
                ("Related papers", "related_papers"),
                ("Noted papers", "noted_papers"),
                ("Cannot judge, so they are Noted", "cannot_judge"),
            )
            if statistics[key]
        ]
    if statistics["without_text"]:
        parts.append(papers_table("No main text, so not judged", statistics["without_text"], "missing", style="yellow"))
    return parts


def featured_parts(statistics: Mapping[str, Any]) -> list[RenderableType]:
    parts: list[RenderableType] = [counts_table("Final tiers", {LABELS[tier]: statistics["counts"][tier] for tier in TIERS})]
    reviewed = ", ".join(f"{count} {LABELS[tier]}" for tier, count in statistics["reviewed"].items())
    parts.append(Text.assemble("Reviewed ", (counted(statistics["candidates"], "Featured candidate"), "bold"), f": {reviewed}" if reviewed else ""))
    if statistics["reviewed_papers"]:
        parts.append(Padding(reviewed_grid(statistics["reviewed_papers"]), INDENT))
    looked = counted(statistics["interested_looked_over"], "paper")
    parts.append(Text.assemble("Looked over ", (f"{looked} judged Interested", "bold"), f": picked {statistics['picked']} as Featured"))
    if statistics["featured_papers"]:
        parts.append(summed_up("Featured papers", statistics["featured_papers"]))
    return parts


def reviewed_grid(rows: Sequence[Mapping[str, Any]]) -> Table:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    for row in rows:
        grid.add_row(row["id"], row["title"])
        grid.add_row("", Text.assemble(f"{LABELS[row['main_text']]} in Main text, now ", (LABELS[row["tier"]], "bold")))
        grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    return grid


def summed_up(title: str, rows: Sequence[Mapping[str, Any]]) -> Group:
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column()
    for row in rows:
        own = [*(["featured candidate"] if row.get(CANDIDATE) else []), *([f"by {row['decided_by']}"] if "decided_by" in row else [])]
        marks = " · ".join([*own, *row["directions"], *filter(None, [row.get("reason")])]) if "directions" in row else row["reason"]
        grid.add_row(row["id"], Text.assemble(row["title"], ("  " + marks, "dim")))
        grid.add_row("", Text(row["summary"], overflow="fold"))
        if "why" in row:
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
    grid.add_row("", Text.assemble("expected ", (row["expected"], "green"), ", judged ", (row["judged"], "red"), f" in {TITLES[row['step']]}"))
    grid.add_row("", Text(row["why"], style="dim", overflow="fold"))
    if row["note"]:
        grid.add_row("", Text(row["note"], style="dim italic", overflow="fold"))
    return grid


def cost_line(summary: Mapping[str, Any], steps: Sequence[str]) -> Text:
    usage = summary["usage"]
    each = [f"{TITLES[step]} ${summary[step]['usage']['cost_usd']:.2f}" for step in steps if "usage" in summary[step]]
    split = f" ({', '.join(each)})" if len(steps) > 1 and each else ""
    return Text(f"Cost: ${usage['cost_usd']:.2f}{split}, {tokens(usage)}")


def tokens(usage: Mapping[str, float]) -> str:
    parts = [f"{usage['input_tokens'] + usage['cache_read_tokens'] + usage['cache_write_tokens']:,.0f} tokens in", f"{usage['output_tokens']:,.0f} out"]
    return ", ".join(parts)


def spaced(parts: list[RenderableType]) -> list[RenderableType]:
    return [each for part in parts for each in (part, Text(""))][:-1]
