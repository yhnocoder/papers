import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.pipeline.compose import STAGE
from axv.pipeline.compose.day import Day, Noted, date_runs
from axv.pipeline.compose.terms import Asked, asked_terms
from axv.pipeline.runtime.runs import read_json, read_jsonl
from axv.pipeline.tiers import FEATURED_TIER, INTERESTED, RELATED

NAME = STAGE
GUIDED = (FEATURED_TIER, INTERESTED, RELATED)
NOTED = (FEATURED_TIER, INTERESTED)
NOTE_FIRST = {FEATURED_TIER: (FEATURED_TIER, INTERESTED), INTERESTED: (INTERESTED, FEATURED_TIER), RELATED: ()}
GUIDES_FILE = "guides.json"
TERMS_FILE = "terms.json"
ABSTRACTS_FILE = "abstracts.jsonl"
PLAN_FILE = "plan.json"
EDITING = "editing"
ABSTRACTS = "abstracts"
WRITTEN_BY = {FEATURED_TIER: EDITING, INTERESTED: EDITING, RELATED: RELATED}


@dataclass(frozen=True, slots=True)
class Previous:
    guides: Mapping[str, Mapping[str, Any]]
    decided: Mapping[str, str]
    abstracts: Mapping[str, Mapping[str, str]]


@dataclass(frozen=True, slots=True)
class Plan:
    rosters: Mapping[str, list[str]]
    writing: list[str]
    kept: Mapping[str, Mapping[str, Any]]
    terms: Asked
    translating: list[str]
    abstracts: Mapping[str, Mapping[str, str]]

    def as_json(self) -> dict[str, Any]:
        terms = {"decided": self.terms.decided, "entries": self.terms.entries, "holders": self.terms.holders}
        return {
            "rosters": self.rosters,
            "writing": self.writing,
            "kept": self.kept,
            "terms": terms,
            "translating": self.translating,
            "abstracts": self.abstracts,
        }

    @classmethod
    def from_json(cls, held: Mapping[str, Any]) -> "Plan":
        terms = held["terms"]
        asked = Asked(terms["decided"], terms["entries"], terms["holders"])
        return cls(held["rosters"], held["writing"], held["kept"], asked, held["translating"], held["abstracts"])

    @property
    def editing(self) -> bool:
        return bool(self.terms.entries) or any(tier in NOTED for tier in self.writing)

    @property
    def guide_chunks(self) -> set[str]:
        return {WRITTEN_BY[tier] for tier in self.writing} | ({EDITING} if self.editing else set())


def latest_file(folder: Path, date: str, name: str) -> Path | None:
    held = [run / NAME / name for run in date_runs(folder, STAGE, date) if (run / NAME / name).is_file()]
    return held[-1] if held else None


def previous_of(folder: Path, date: str) -> Previous:
    guides, terms, abstracts = (latest_file(folder, date, name) for name in (GUIDES_FILE, TERMS_FILE, ABSTRACTS_FILE))
    return Previous(
        guides=read_json(guides) if guides else {},
        decided=read_json(terms)["ids"] if terms else {},
        abstracts={row["id"]: row for row in read_jsonl(abstracts)} if abstracts else {},
    )


def rosters_of(day: Day, tiers: Mapping[str, str]) -> dict[str, list[str]]:
    def guided(paper: str, tier: str) -> bool:
        return tier not in NOTED or note_for(day, paper, tier) is not None

    return {tier: sorted(paper for paper, each in tiers.items() if each == tier and guided(paper, tier)) for tier in GUIDED}


def plan_of(day: Day, tiers: Mapping[str, str], previous: Previous, glossary: Mapping[str, Mapping[str, str]], rewrite: Sequence[str]) -> Plan:
    rosters = rosters_of(day, tiers)
    writing = [tier for tier in GUIDED if rosters[tier] and (tier in rewrite or (previous.guides.get(tier) or {}).get("papers") != rosters[tier])]
    kept = {tier: previous.guides[tier] for tier in GUIDED if rosters[tier] and tier not in writing}
    translating = [paper for paper in rosters[RELATED] if day.in_scope(paper) and paper not in previous.abstracts]
    return Plan(rosters, writing, kept, asked_terms(list(day.notes.values()), previous.decided, glossary), translating, previous.abstracts)


def note_for(day: Day, paper: str, tier: str) -> Noted | None:
    return next((day.notes[paper, each] for each in NOTE_FIRST[tier] if (paper, each) in day.notes), None)


def abstract_of(paper: Mapping[str, Any]) -> str:
    return " ".join(paper["abstract"].split())


def editing_item(day: Day, plan: Plan) -> dict[str, Any]:
    titles = {paper["id"]: paper["title"] for paper in day.papers}

    def described(paper: str, tier: str) -> dict[str, Any]:
        note = note_for(day, paper, tier)
        return {"id": paper, "title": titles[paper], "note": note and str(note.path)}

    guides = {tier: [described(paper, tier) for paper in plan.rosters[tier]] for tier in plan.writing if WRITTEN_BY[tier] == EDITING}
    return {"id": EDITING, "guides": guides, "terms": [plan.terms.entries[term] for term in plan.terms.entries]}


def related_item(day: Day, plan: Plan) -> dict[str, Any]:
    by_id = {paper["id"]: paper for paper in day.papers}

    def described(paper: str) -> dict[str, Any]:
        summary = day.main_text.get(paper, {}).get("summary")
        return {"id": paper, "title": by_id[paper]["title"], "summary": summary, "abstract": abstract_of(by_id[paper])}

    return {"id": RELATED, "papers": [described(paper) for paper in plan.rosters[RELATED]]}


def abstract_items(day: Day, plan: Plan) -> list[dict[str, Any]]:
    by_id = {paper["id"]: paper for paper in day.papers}
    return [{"id": paper, "title": by_id[paper]["title"], "abstract": abstract_of(by_id[paper])} for paper in plan.translating]


def work_of(day: Day, plan: Plan) -> list[dict[str, Any]]:
    guiding = [*([editing_item(day, plan)] if plan.editing else []), *([related_item(day, plan)] if RELATED in plan.writing else [])]
    return [*guiding, *abstract_items(day, plan)]


def glossary_terms(path: Path) -> list[dict[str, str]]:
    return json.loads(path.read_text(encoding="utf-8"))["terms"]
