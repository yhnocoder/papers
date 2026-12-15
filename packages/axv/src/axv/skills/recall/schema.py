from typing import Annotated, Literal, cast, get_args

from pydantic import AfterValidator, BaseModel, ConfigDict, Discriminator, Field, StringConstraints, Tag, TypeAdapter, ValidationError

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Direction = Literal["model", "efficiency", "behavior", "agent", "retrieval", "safety", "other"]
UnrelatedReason = Literal["not_llm_or_retrieval", "domain_specific", "social_study", "excluded_topic", "direction_exclusion"]
NarrowReason = Literal["task_specific"]
UnsureReason = Literal["target", "impact", "generality"]
CannotJudgeReason = Literal["unclear", "conflict", "uncovered", "questionable", "other"]


def without_repeats(directions: list[Direction]) -> list[Direction]:
    if len(set(directions)) != len(directions):
        raise ValueError("同一个方向写了两次")
    return directions


Directions = Annotated[list[Direction], AfterValidator(without_repeats)]


class Judgment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    summary_draft: Text = Field(description="一句中文，只说这篇论文解决了什么问题、贡献是什么，不带判断，不超过 40 字")
    directions: Directions = Field(description="论文所属的全部方向，不分先后")
    why: Text = Field(description="一到两句中文，做出这个判断的依据")


class Want(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    interest: Literal["want"] = Field(description="想看：路线相关，方法通用。")
    reason: None = None
    question: None = None


class Unrelated(Judgment):
    directions: Directions = Field(max_length=0, description="固定为空数组")
    why: Text = Field(description="一到两句中文，写明论文不满足哪个条件，或者落在哪个主题、哪条「不要」里")
    interest: Literal["no"] = Field(description="不想看：在第一步就判掉的论文，不属于任何方向。")
    reason: UnrelatedReason
    question: None = None


class Narrow(Judgment):
    directions: Directions = Field(min_length=1, description="论文所属的全部方向，不分先后，至少一个")
    why: Text = Field(description="一到两句中文，写明贡献依赖的是哪一个任务、环境、工具或语种")
    interest: Literal["no"] = Field(description="不想看：路线相关，但在第二步判为不够通用。")
    reason: NarrowReason
    question: None = None


class Unsure(Judgment):
    directions: Directions = Field(description="补上所缺的事实后论文可能属于的方向，没有则为空数组")
    why: Text = Field(description="一到两句中文，写明是哪条规定需要这项事实")
    interest: Literal["unsure"] = Field(description="待定：摘要缺少判断所需的事实。")
    reason: UnsureReason
    question: Text = Field(description="把摘要没有交代的那项事实写成一个问题，Ranking 读正文时据此去找答案")


class CannotJudge(Judgment):
    directions: Directions = Field(description="论文可能属于的方向，没有则为空数组")
    why: Text = Field(description="一到两句中文，写明是文档的哪一处规定出了问题、问题是什么")
    interest: Literal["cannot_judge"] = Field(description="无法判断：这份文档的问题影响了这篇论文的结论。")
    reason: CannotJudgeReason
    question: None = None


def field_of(row: object, name: str) -> object:
    return cast("dict[str, object]", row).get(name) if isinstance(row, dict) else None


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
REASONS = [reason for group in (UnrelatedReason, NarrowReason, UnsureReason, CannotJudgeReason) for reason in get_args(group)]


def row_problems(row: object) -> list[str]:
    try:
        JUDGMENT.validate_python(row)
    except ValidationError as error:
        return [f"{'.'.join(str(part) for part in problem['loc'][1:]) or '整行'}：{problem['msg']}" for problem in error.errors()]
    return []
