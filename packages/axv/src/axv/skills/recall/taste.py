from typing import Annotated, Literal

from pydantic import AfterValidator, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Direction = Literal["model", "efficiency", "behavior", "agent", "retrieval", "safety", "other"]
UnrelatedReason = Literal["not_llm_or_retrieval", "domain_specific", "social_study", "excluded_topic", "direction_exclusion"]
NarrowReason = Literal["task_specific"]
CannotJudgeReason = Literal["unclear", "conflict", "uncovered", "questionable", "other"]


def without_repeats(directions: list[Direction]) -> list[Direction]:
    if len(set(directions)) != len(directions):
        raise ValueError("同一个方向写了两次")
    return directions


Directions = Annotated[list[Direction], AfterValidator(without_repeats)]
