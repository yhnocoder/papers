from typing import Annotated, Literal, Self, get_args

from checking import Text
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator
from taste import Aspect, CannotJudgeReason, Directions, directions_against_aspect


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary: Text = Field(description="一句中文，只说这篇论文解决了什么问题、贡献是什么，不带判断，不超过 40 字")
    directions: Directions = Field(description="论文所属的全部方向，不分先后")
    why: Text = Field(description="一到两句中文，做出这个判断的依据")


class Want(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    interest: Literal["want"] = Field(description="想看：五个方面都满足。")
    reason: None = None
    question: None = None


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
    question: None = None

    @model_validator(mode="after")
    def directions_only_past_the_direction_aspect(self) -> Self:
        directions_against_aspect(self.reason, self.directions)
        return self


class Unsure(Judgment):
    directions: Directions = Field(description="补上所缺的事实后论文可能属于的方向，没有则为空数组")
    why: Text = Field(description="一到两句中文，写明是哪条规定需要这项事实")
    interest: Literal["unsure"] = Field(description="待定：摘要缺少判断所需的事实。")
    reason: Aspect = Field(description="摘要看不出论文能不能通过的那个方面的名字")
    question: Text = Field(description="把摘要没有交代的那项事实写成一个问题，正文筛选时据此去找答案")


class CannotJudge(Judgment):
    directions: Directions = Field(description="论文可能属于的方向，没有则为空数组")
    why: Text = Field(description="一到两句中文，写明是文档的哪一处规定出了问题、问题是什么")
    interest: Literal["cannot_judge"] = Field(description="无法判断：文档的问题影响了这篇论文的结论。")
    reason: CannotJudgeReason
    question: None = None


AnyJudgment = Annotated[Want | No | Unsure | CannotJudge, Field(discriminator="interest")]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = [reason for group in (Aspect, CannotJudgeReason) for reason in get_args(group)]
