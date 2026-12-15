from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator
from taste import CannotJudgeReason, Directions, NarrowReason, Text, UnrelatedReason

ContributionReason = Literal["weak_contribution", "vague_claims"]
EnoughReason = Literal["technical_report"]
NotedReason = Literal[ContributionReason, CannotJudgeReason]
OutOfScopeReason = Literal[UnrelatedReason, NarrowReason]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary: Text = Field(description="一到两句中文：做了什么（具体的方法）和关键结果（在什么模型或规模上、比什么基线好多少，带数字）")
    directions: Directions = Field(description="论文所属的全部方向，不分先后，不属于任何方向则为空数组")
    answer: Text | None = Field(description="摘要筛选留下的问题在正文里的答案；papers.md 里这篇有问题时必须写，没有问题时为 null")
    why: Text = Field(description="一到两句中文，做出这个判断的依据，写明依据的是正文里的哪项事实")


class Enough(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    reason: EnoughReason | None = Field(description="满足「工业级的技术报告」时写 technical_report，否则为 null")
    featured_candidate: bool = Field(description="觉得论文有意思或做得好时为 true，下一步会读正文复判它够不够 Featured；否则为 false")


class Interested(Enough):
    why: Text = Field(description="一到两句中文，写明它为什么值得读一篇完整的笔记，依据的是正文里的哪项事实")
    tier: Literal["interested"] = Field(description="Interested：在范围里，贡献够，并且值得读一篇完整的笔记。")


class Related(Enough):
    tier: Literal["related"] = Field(description="Related：在范围里，贡献够，但读者知道它存在、看一两句总结就够了。")


class Noted(Judgment):
    why: Text = Field(
        description=(
            "一到两句中文。贡献不够的，写明「贡献够不够」的哪一条站不住、依据是正文里的哪项事实；判断不了的，写明是 taste.md 的哪一处规定出了问题、问题是什么"
        )
    )
    tier: Literal["noted"] = Field(description="Noted：在范围里，但贡献弱或说法空泛；或者读完正文，仍然因为 taste.md 的问题判断不了。默认折叠。")
    reason: NotedReason

    @model_validator(mode="after")
    def in_a_direction_when_judged_weak(self) -> Self:
        if self.reason in get_args(ContributionReason) and not self.directions:
            raise ValueError(f"reason 是 {self.reason} 时，论文在范围里，directions 至少写一个方向")
        return self


class Out(Judgment):
    why: Text = Field(description="一到两句中文，写明论文不满足 taste.md 的哪个条件，或者落在哪个主题、哪条「不要」里，或者贡献依赖哪一个任务")
    tier: Literal["out"] = Field(description="筛掉：不在范围里，即 taste.md 判为不想看。不出现。")
    reason: OutOfScopeReason


AnyJudgment = Annotated[Interested | Related | Noted | Out, Field(discriminator="tier")]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = [reason for group in (EnoughReason, NotedReason, OutOfScopeReason) for reason in get_args(group)]
