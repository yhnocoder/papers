from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

TermId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]


class Same(BaseModel):
    model_config = ConfigDict(extra="forbid")

    terms: list[TermId] = Field(min_length=2, description="说的是同一个概念的几个术语 id：terms.md 里今天新起的，加上术语表里已有的（最多一个）")
    keep: TermId = Field(description="合成一条后用的 id：组里有术语表已有的 id 时就是它；否则从组里挑一个")
    better: TermId | None = Field(description="keep 是术语表已有的 id、而组里某个新术语的解释比术语表里的更好时，写那个新术语的 id；否则为 null")


class Edited(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Literal["editing"] = Field(description="原样照抄 papers.jsonl 里的 id")
    same: list[Same] = Field(description="要合成一条的术语，每组一项；没有就写 []")


JUDGMENT = TypeAdapter(Edited)
REASONS: list[str] = []
