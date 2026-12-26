from typing import Annotated, Literal, Self, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .taste import Aspect, CannotJudgeReason, Directions, Text, directions_against_aspect

RelatedReason = Literal["distant", "dated", "small_scale", "minor", "impractical", "other"]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary: Text = Field(description="一句中文，只说这篇论文解决了什么问题、贡献是什么，不带判断，不超过 40 字")
    directions: Directions = Field(description="论文所属的全部方向，不分先后")
    why: Text = Field(description="一到两句中文，做出这个判断的依据")


class Beyond(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    interest: Literal["beyond"] = Field(description="Related 以上：在范围里，读者想每天看到，交给正文筛选分档。")
    reason: None = None


class Related(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    why: Text = Field(
        description="一到两句中文，写明依据的是摘要里的哪项事实，例如题目是什么、用的是哪个模型、在多大规模上验证"
    )
    interest: Literal["related"] = Field(
        description="Related：在范围里，但读者不太感兴趣，或者摘要里已经看得出不值得细看。"
    )
    reason: RelatedReason = Field(description="判 Related 依据的那一类事实；不止一类时，写最能说明问题的那一类")


class No(Judgment):
    directions: Directions = Field(
        description=(
            "论文所属的全部方向，不分先后。方向只在论文通过「方向」这个方面时记下："
            "reason 是 generality 时，论文已经通过了方向，至少写一个；reason 是其余四个方面之一时，检查在方向或更早的方面停下，写空数组"
        )
    )
    why: Text = Field(
        description=(
            "一到两句中文，写明论文在不满足的那个方面差在哪里：研究的对象是什么、成果是给谁的、是哪一种文章、"
            "落在哪条「不要」里或者没达到哪一点要求，或者贡献依赖的是哪一个任务、环境、工具或语种"
        )
    )
    interest: Literal["no"] = Field(description="不想看：五个方面里有一个不满足。")
    reason: Aspect = Field(description="不满足的那个方面的名字；不止一个不满足时，写顺序最靠前的那个")

    @model_validator(mode="after")
    def directions_only_past_the_direction_aspect(self) -> Self:
        directions_against_aspect(self.reason, self.directions)
        return self


class CannotJudge(Judgment):
    directions: Directions = Field(description="论文可能属于的方向，没有则为空数组")
    why: Text = Field(description="一到两句中文，写明是文档的哪一处规定出了问题、问题是什么")
    interest: Literal["cannot_judge"] = Field(description="无法判断：文档的问题影响了这篇论文的结论。")
    reason: CannotJudgeReason


AnyJudgment = Annotated[Beyond | Related | No | CannotJudge, Field(discriminator="interest")]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = [reason for group in (RelatedReason, Aspect, CannotJudgeReason) for reason in get_args(group)]
SUMMARY_LIMIT = 10
