from typing import Annotated, Literal

from pydantic import AfterValidator, StringConstraints

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Direction = Literal["model", "efficiency", "behavior", "agent", "retrieval", "safety", "other"]
Aspect = Literal["field", "audience", "genre", "direction", "generality"]
CannotJudgeReason = Literal["unclear", "conflict", "uncovered", "questionable", "other"]


def without_repeats(directions: list[Direction]) -> list[Direction]:
    if len(set(directions)) != len(directions):
        raise ValueError("同一个方向写了两次")
    return directions


Directions = Annotated[list[Direction], AfterValidator(without_repeats)]


def directions_against_aspect(reason: Aspect, directions: list[Direction]) -> None:
    if reason == "generality" and not directions:
        raise ValueError(
            "reason 是 generality，表示论文前四个方面都满足、已经通过了方向，只是通用性不满足，所以 directions 至少写一个方向。"
            "如果论文其实不属于任何方向，或者没达到所属方向的要求，reason 改写 direction，directions 保持空数组"
        )
    if reason != "generality" and directions:
        raise ValueError(
            f"reason 是 {reason}，表示检查在这个方面停下，论文没有通过方向，方向只在通过时才记下，所以 directions 应为空数组。"
            "如果论文其实前四个方面都满足、只是通用性不满足，reason 改写 generality，directions 保留"
        )
