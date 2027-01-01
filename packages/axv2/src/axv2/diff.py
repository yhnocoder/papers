from dataclasses import dataclass, fields
from difflib import unified_diff
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .day import Day


@dataclass(frozen=True)
class NoteDiff:
    title: bool
    original_title: bool
    body: str
    kind: bool
    figures: bool
    terms: bool

    @property
    def changes(self) -> list[str]:
        return [f.name for f in fields(self) if getattr(self, f.name)]


@dataclass(frozen=True)
class DayDiff:
    added: set[str]
    removed: set[str]
    modified: dict[str, NoteDiff]
    briefing: bool
    glossary: bool
    related: bool
    metadata: bool

    def __bool__(self) -> bool:
        return any(getattr(self, f.name) for f in fields(self))

    def __str__(self) -> str:
        lines = [f"{len(self.added)} added, {len(self.removed)} removed, {len(self.modified)} modified"]
        lines.extend(f"+ {name}" for name in sorted(self.added))
        lines.extend(f"- {name}" for name in sorted(self.removed))
        lines.extend(f"  {name}  {', '.join(diff.changes)}" for name, diff in self.modified.items())
        for key in ("briefing", "glossary", "related", "metadata"):
            lines.append(f"{key}  {'changed' if getattr(self, key) else 'unchanged'}")
        return "\n".join(lines)


def compare(day: "Day", base: "Day | None") -> DayDiff:
    if base and day.date != base.date:
        raise ValueError("Cannot compare different publication dates")
    old = {n.paper.name: n for n in base.notes} if base else {}
    new = {n.paper.name: n for n in day.notes}
    if base is None:
        return DayDiff(
            set(new),
            set(),
            {},
            bool(day.briefing.markdown()),
            bool(day.glossary.terms),
            bool(day.related),
            bool(day.bylines or day.submitted),
        )
    modified = {}
    for name in sorted(old.keys() & new.keys()):
        a, b = old[name], new[name]
        body = "\n".join(unified_diff(a.body.split("\n"), b.body.split("\n"), "before", "after", lineterm=""))
        delta = NoteDiff(
            a.title != b.title,
            a.original_title != b.original_title,
            body,
            a.kind != b.kind,
            base.figures.get(name, {}) != day.figures.get(name, {}),
            a.terms != b.terms,
        )
        if delta.changes:
            modified[name] = delta
    metadata = (
        base.bylines != day.bylines
        or base.submitted != day.submitted
        or [n.paper.name for n in base.featured] != [n.paper.name for n in day.featured]
    )
    return DayDiff(
        new.keys() - old.keys(),
        old.keys() - new.keys(),
        modified,
        day.briefing != base.briefing,
        day.glossary != base.glossary,
        day.related != base.related,
        metadata,
    )
