from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from axv.errors import AxvError
from axv.recall.asked import lines_of, paper_in
from axv.recall.summary import ENTERS_RANKING

ENTERS = "in"
STAYS_OUT = "out"
EXPECTED = (ENTERS, STAYS_OUT)


class ExpectationError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Expectations:
    file: Path
    expected: Mapping[str, str]


def read_expectations(path: Path, papers: Sequence[str]) -> Expectations:
    expected: dict[str, str] = {}
    for number, fields in lines_of(path):
        match fields:
            case [target, wanted] if wanted in EXPECTED:
                paper = paper_in(path, number, target)
            case _:
                raise ExpectationError(f"{path} line {number}: write a paper, then {ENTERS} or {STAYS_OUT}, like 2606.05633 {STAYS_OUT}")
        if paper in expected:
            raise ExpectationError(f"{path} line {number}: {paper} is expected a second time")
        expected[paper] = wanted
    if not expected:
        raise ExpectationError(f"{path} expects nothing; each line names a paper, then {ENTERS} or {STAYS_OUT}")
    if strangers := [paper for paper in expected if paper not in papers]:
        raise ExpectationError(f"{path} expects papers this run does not judge: {', '.join(strangers)}")
    return Expectations(path, expected)


def comparison(expectations: Expectations, judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> dict[str, Any]:
    expected = expectations.expected
    judged = {row["id"]: row for row in judgments}
    missed = [
        {"id": paper, "title": titles.get(paper, ""), "expected": wanted, **verdict(judged[paper])}
        for paper, wanted in expected.items()
        if paper in judged and entered(judged[paper]) != wanted
    ]
    unjudged = [paper for paper in expected if paper not in judged]
    return {
        "file": str(expectations.file),
        "papers": len(expected),
        "as_expected": len(expected) - len(missed) - len(unjudged),
        "not_as_expected": missed,
        "unjudged": unjudged,
    }


def entered(row: Mapping[str, Any]) -> str:
    return ENTERS if row["interest"] in ENTERS_RANKING else STAYS_OUT


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    return {"interest": row["interest"], "reason": row["reason"], "directions": row["directions"], "why": row["why"], "question": row["question"]}
