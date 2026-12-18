from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from axv.pipeline.compose.day import Noted

ENTRY_FIELDS = ("id", "term", "en", "def")


@dataclass(frozen=True, slots=True)
class Asked:
    decided: Mapping[str, str]
    entries: Mapping[str, Mapping[str, str]]
    holders: Mapping[str, list[str]]


@dataclass(slots=True)
class Merged:
    ids: dict[str, str]
    added: list[dict[str, str]] = field(default_factory=list[dict[str, str]])
    merged: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    better: list[dict[str, str]] = field(default_factory=list[dict[str, str]])


def handle(paper: str, term: str) -> str:
    return f"{paper}/{term}"


def asked_terms(notes: Sequence[Noted], decided: Mapping[str, str], glossary: Mapping[str, Mapping[str, str]]) -> Asked:
    settled = dict(decided)
    entries: dict[str, Mapping[str, str]] = {}
    holders: dict[str, list[str]] = {}
    for note in sorted(notes, key=lambda note: (note.paper, note.tier)):
        for term in note.terms:
            named = handle(note.paper, term["id"])
            if named in settled:
                continue
            if term["id"] in glossary:
                settled[named] = term["id"]
                continue
            entries.setdefault(term["id"], {name: term[name] for name in ENTRY_FIELDS} | {"paper": note.paper})
            holders.setdefault(term["id"], [])
            if named not in holders[term["id"]]:
                holders[term["id"]].append(named)
    return Asked(settled, entries, holders)


def merged(asked: Asked, groups: Sequence[Mapping[str, Any]], glossary: Mapping[str, Mapping[str, str]]) -> Merged:
    final = {term: term for term in asked.entries}
    result = Merged(dict(asked.decided))
    for group in groups:
        keep = group["keep"]
        gone = [term for term in group["terms"] if term != keep]
        for term in gone:
            final[term] = keep
        result.merged.append({"into": keep, "from": gone})
        if group.get("better"):
            new = asked.entries[group["better"]]
            result.better.append({"id": keep, "old": glossary[keep]["def"], "new": new["def"], "from": handle(new["paper"], new["id"])})
    for term, holders in asked.holders.items():
        result.ids |= dict.fromkeys(holders, final[term])
    result.added = [{name: asked.entries[term][name] for name in ENTRY_FIELDS} for term, kept in final.items() if kept == term]
    return result


def grown(glossary: Sequence[Mapping[str, str]], added: Sequence[Mapping[str, str]]) -> list[dict[str, str]]:
    known = {term["id"] for term in glossary}
    return [*map(dict, glossary), *(dict(term) for term in added if term["id"] not in known)]
