from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from taste import CannotJudgeReason, Directions, NarrowReason, Text, UnrelatedReason

ContributionReason = Literal["weak_contribution", "vague_claims"]
KeepReason = Literal["technical_report"]
OutOfScopeReason = Literal[UnrelatedReason, NarrowReason]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary: Text = Field(description="一到两句中文：做了什么（具体的方法）和关键结果（在什么模型或规模上、比什么基线好多少，带数字）")
    directions: Directions = Field(description="论文所属的全部方向，不分先后，不属于任何方向则为空数组")
    answer: Text | None = Field(description="摘要筛选留下的问题在正文里的答案；papers.md 里这篇有问题时必须写，没有问题时为 null")
    why: Text = Field(description="一到两句中文，做出这个判断的依据，写明依据的是正文里的哪项事实")


class Keep(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    verdict: Literal["keep"] = Field(description="留下：在范围里，贡献也够。进入 Ranking，可以进任何一档。")
    reason: KeepReason | None = Field(description="满足「工业级的技术报告」时写 technical_report，否则为 null")


class RelatedOnly(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    why: Text = Field(description="一到两句中文，写明「贡献够不够」的哪一条站不住，依据是正文里的哪项事实")
    verdict: Literal["related_only"] = Field(description="只够 Related：在范围里，但贡献太弱或说法空泛。进入 Ranking，最高只到 Related 档。")
    reason: ContributionReason


class OutOfScope(Judgment):
    why: Text = Field(description="一到两句中文，写明论文不满足 taste.md 的哪个条件，或者落在哪个主题、哪条「不要」里，或者贡献依赖哪一个任务")
    verdict: Literal["drop"] = Field(description="筛掉：不在范围里，即 taste.md 判为不想看。不进入 Ranking。")
    reason: OutOfScopeReason


class CannotJudge(Judgment):
    why: Text = Field(description="一到两句中文，写明是 taste.md 的哪一处规定出了问题、问题是什么")
    verdict: Literal["cannot_judge"] = Field(description="无法判断：读完正文，仍然因为 taste.md 的问题下不了结论。论文进入 Ranking，并单独列出。")
    reason: CannotJudgeReason


AnyJudgment = Annotated[Keep | RelatedOnly | OutOfScope | CannotJudge, Field(discriminator="verdict")]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = [reason for group in (KeepReason, ContributionReason, OutOfScopeReason, CannotJudgeReason) for reason in get_args(group)]
