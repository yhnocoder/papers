from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.asked import lines_of, paper_in
from axv.recall.tiers import MAIN_TEXT_TIERS, OUT, TIERS, at_least

ENTERS = "in"
STAYS_OUT = "out"
AT_LEAST = "+"
NEXT_STEP = (ENTERS, STAYS_OUT)
THROUGH_MAIN_TEXT = MAIN_TEXT_TIERS
THROUGH_FEATURED = TIERS
EVERY_VALUE = (*NEXT_STEP, *TIERS)


class ExpectationError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Expectations:
    file: Path
    expected: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Outcome:
    step: str
    tier: str
    shown: Mapping[str, Any]


def accepted(wanted: str, values: Sequence[str]) -> bool:
    floor = wanted.removesuffix(AT_LEAST)
    if floor == wanted:
        return wanted in values
    return floor in values and floor in TIERS and floor != OUT


def choices_of(values: Sequence[str]) -> str:
    named = f"{', '.join(values[:-1])} or {values[-1]}"
    floors = [f"{value}{AT_LEAST}" for value in values if accepted(f"{value}{AT_LEAST}", values)]
    return f"{named}, or {', '.join(floors[:-1])} or {floors[-1]} for that tier or above" if floors else named


def read_expectations(path: Path, papers: Sequence[str], values: Sequence[str]) -> Expectations:
    choices = choices_of(values)
    expected: dict[str, str] = {}
    for number, fields in lines_of(path):
        match fields:
            case [target, wanted] if accepted(wanted, values):
                paper = paper_in(path, number, target)
            case [_, wanted] if accepted(wanted, EVERY_VALUE):
                raise ExpectationError(f"{path} line {number}: {wanted} is decided by a step this command does not run; expect {choices}")
            case _:
                raise ExpectationError(f"{path} line {number}: write a paper, then {choices}, like 2606.05633 {STAYS_OUT}")
        if paper in expected:
            raise ExpectationError(f"{path} line {number}: {paper} is expected a second time")
        expected[paper] = wanted
    if not expected:
        raise ExpectationError(f"{path} expects nothing; each line names a paper, then {choices}")
    if strangers := [paper for paper in expected if paper not in papers]:
        raise ExpectationError(f"{path} expects papers this run does not judge: {', '.join(strangers)}")
    return Expectations(path, expected)


def met(wanted: str, outcome: Outcome) -> bool:
    floor = wanted.removesuffix(AT_LEAST)
    if floor != wanted:
        return at_least(outcome.tier, floor)
    return outcome.tier == wanted


def comparison(expectations: Expectations, outcomes: Mapping[str, Outcome], titles: Mapping[str, str]) -> dict[str, Any]:
    expected = expectations.expected
    missed = [
        {
            "id": paper,
            "title": titles.get(paper, ""),
            "expected": wanted,
            "step": outcomes[paper].step,
            "tier": outcomes[paper].tier,
            **outcomes[paper].shown,
        }
        for paper, wanted in expected.items()
        if paper in outcomes and not met(wanted, outcomes[paper])
    ]
    unjudged = [paper for paper in expected if paper not in outcomes]
    return {
        "file": str(expectations.file),
        "papers": len(expected),
        "as_expected": len(expected) - len(missed) - len(unjudged),
        "not_as_expected": missed,
        "unjudged": unjudged,
    }
