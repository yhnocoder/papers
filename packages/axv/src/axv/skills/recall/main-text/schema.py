from typing import Annotated, Literal, Self, get_args

from checking import Text
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator
from taste import Aspect, CannotJudgeReason, Directions, directions_against_aspect

InterestedReason = Literal["technical_report", "solid", "interesting"]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary: Text = Field(description="一到两句中文：做了什么（具体的方法）和关键结果（在什么模型或规模上、比什么基线好多少，带数字）")
    directions: Directions = Field(description="论文所属的全部方向，不分先后，不属于任何方向则为空数组")
    answer: Text | None = Field(description="摘要筛选留下的问题在正文里的答案；papers.md 里这篇有问题时必须写，没有问题时为 null")
    why: Text = Field(description="一到两句中文，做出这个判断的依据，写明依据的是正文里的哪项事实")


class Interested(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    why: Text = Field(
        description="一到两句中文，写明它为什么值得读一篇完整的笔记：是工业级的技术报告、做得扎实且读者用得上，或者思路出乎意料，依据的是正文里的哪项事实"
    )
    tier: Literal["interested"] = Field(description="Interested：在范围里，值得读一篇完整的笔记")
    reason: InterestedReason = Field(
        description=("主要凭哪一条进的 Interested：technical_report（工业级的技术报告）、solid（做得扎实，并且读者用得上）或 interesting（思路出乎意料）")
    )
    featured_candidate: bool = Field(description="觉得论文有意思或做得好时为 true，提名它由下一步读正文决定是否为 Featured；否则为 false")


class Related(Judgment):
    why: Text = Field(
        description=(
            "中文。下得了结论的，交代进 Interested 的三条都不满足：是不是工业级技术报告，"
            "为什么不算做得扎实且读者用得上，为什么思路不算出乎意料，依据的是正文里的哪项事实；"
            "下不了结论的，写明是 taste.md 的哪一处规定出了问题、问题是什么"
        )
    )
    tier: Literal["related"] = Field(description="Related：在范围里，看一两句总结就够了；或者照 taste.md 下不了结论")
    reason: CannotJudgeReason | None = Field(description="照 taste.md 下不了结论时，写无法判断的原因；否则为 null")

    @model_validator(mode="after")
    def in_a_direction_when_judged(self) -> Self:
        if self.reason is None and not self.directions:
            raise ValueError("reason 为 null 时，论文在范围里，directions 至少写一个方向")
        return self


class Out(Judgment):
    directions: Directions = Field(
        description=(
            "论文所属的全部方向，不分先后。方向只在论文通过「方向」这个方面时记下："
            "reason 是 generality 时，论文已经通过了方向，至少写一个；reason 是其余四个方面之一时，检查在方向或更早的方面停下，写空数组"
        )
    )
    why: Text = Field(
        description=(
            "一到两句中文，写明论文在这个方面差在哪里、依据的是正文里的哪项事实："
            "研究的对象是什么、成果是给谁的、是哪一种文章、落在哪条「不要」里、没达到哪一点要求，或者贡献依赖哪一个任务"
        )
    )
    tier: Literal["out"] = Field(description="筛掉：不在范围里，即 taste.md 的五个方面里有一个不满足")
    reason: Aspect = Field(description="不满足的那个方面的名字；不止一个不满足时，写顺序最靠前的那个")

    @model_validator(mode="after")
    def directions_only_past_the_direction_aspect(self) -> Self:
        directions_against_aspect(self.reason, self.directions)
        return self


AnyJudgment = Annotated[Interested | Related | Out, Field(discriminator="tier")]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = [reason for group in (InterestedReason, CannotJudgeReason, Aspect) for reason in get_args(group)]
