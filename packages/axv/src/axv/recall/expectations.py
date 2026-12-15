from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.asked import lines_of, paper_in
from axv.recall.main_text import KEEP, RELATED_ONLY

ENTERS = "in"
STAYS_OUT = "out"
KEPT = "keep"
RELATED = "related"
NEXT_STEP = (ENTERS, STAYS_OUT)
MAIN_TEXT_VERDICTS = {KEPT: KEEP, RELATED: RELATED_ONLY}
THROUGH_MAIN_TEXT = (*NEXT_STEP, *MAIN_TEXT_VERDICTS)


class ExpectationError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Expectations:
    file: Path
    expected: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Outcome:
    step: str
    entered: bool
    verdict: str
    shown: Mapping[str, Any]


def read_expectations(path: Path, papers: Sequence[str], values: Sequence[str]) -> Expectations:
    choices = f"{', '.join(values[:-1])} or {values[-1]}"
    expected: dict[str, str] = {}
    for number, fields in lines_of(path):
        match fields:
            case [_, wanted] if wanted in MAIN_TEXT_VERDICTS and wanted not in values:
                raise ExpectationError(f"{path} line {number}: {wanted} is a verdict of Main text, which this command does not run; expect {choices}")
            case [target, wanted] if wanted in values:
                paper = paper_in(path, number, target)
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
    if wanted in MAIN_TEXT_VERDICTS:
        return outcome.verdict == MAIN_TEXT_VERDICTS[wanted]
    return outcome.entered == (wanted == ENTERS)


def comparison(expectations: Expectations, outcomes: Mapping[str, Outcome], titles: Mapping[str, str]) -> dict[str, Any]:
    expected = expectations.expected
    missed = [
        {
            "id": paper,
            "title": titles.get(paper, ""),
            "expected": wanted,
            "step": outcomes[paper].step,
            "verdict": outcomes[paper].verdict,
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
