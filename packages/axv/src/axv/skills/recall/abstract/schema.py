from typing import Annotated, Literal, get_args

from checking import field_of
from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag, TypeAdapter
from taste import Aspect, CannotJudgeReason, Directions, NarrowReason, Text, UnrelatedReason


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary_draft: Text = Field(description="一句中文，只说这篇论文解决了什么问题、贡献是什么，不带判断，不超过 40 字")
    directions: Directions = Field(description="论文所属的全部方向，不分先后")
    why: Text = Field(description="一到两句中文，做出这个判断的依据")


class Want(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    interest: Literal["want"] = Field(description="想看：五个方面都满足。")
    reason: None = None
    question: None = None


class Unrelated(Judgment):
    directions: Directions = Field(max_length=0, description="固定为空数组")
    why: Text = Field(
        description="一到两句中文，写明论文在这个方面差在哪里：改进的对象是什么、成果是给谁的、是哪一种文章、落在哪条「不要」里，或者没达到哪一点要求"
    )
    interest: Literal["no"] = Field(description="不想看：领域、受众、体裁、方向里有一个不满足。")
    reason: UnrelatedReason = Field(description="不满足的那个方面的名字；不止一个不满足时，写顺序最靠前的那个")
    question: None = None


class Narrow(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    why: Text = Field(description="一到两句中文，写明贡献依赖的是哪一个任务、环境、工具或语种")
    interest: Literal["no"] = Field(description="不想看：前四个方面都满足，通用性不满足。")
    reason: NarrowReason = Field(description="固定为 generality")
    question: None = None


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


def kind_of(row: object) -> str | None:
    interest = field_of(row, "interest")
    if interest == "no":
        return "narrow" if field_of(row, "reason") in get_args(NarrowReason) else "unrelated"
    return interest if isinstance(interest, str) else None


AnyJudgment = Annotated[
    Annotated[Want, Tag("want")]
    | Annotated[Unrelated, Tag("unrelated")]
    | Annotated[Narrow, Tag("narrow")]
    | Annotated[Unsure, Tag("unsure")]
    | Annotated[CannotJudge, Tag("cannot_judge")],
    Discriminator(kind_of),
]
JUDGMENT = TypeAdapter(AnyJudgment)
REASONS = list(dict.fromkeys(reason for group in (UnrelatedReason, NarrowReason, CannotJudgeReason) for reason in get_args(group)))
