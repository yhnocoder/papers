from typing import Annotated, Literal

from pydantic import AfterValidator, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Direction = Literal["model", "efficiency", "behavior", "agent", "retrieval", "safety", "other"]
UnrelatedReason = Literal["field", "audience", "genre", "direction"]
NarrowReason = Literal["generality"]
Aspect = Literal[UnrelatedReason, NarrowReason]
CannotJudgeReason = Literal["unclear", "conflict", "uncovered", "questionable", "other"]


def without_repeats(directions: list[Direction]) -> list[Direction]:
    if len(set(directions)) != len(directions):
        raise ValueError("同一个方向写了两次")
    return directions


Directions = Annotated[list[Direction], AfterValidator(without_repeats)]
