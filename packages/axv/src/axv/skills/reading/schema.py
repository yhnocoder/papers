from typing import Annotated

from checking import Text
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter

TermId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]


class Term(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: TermId = Field(description="新起的 id：小写英文单词或数字，用连字符连接，例如 dual-column-tp；正文里写成 [[id]] 或 [[id|显示文字]]")
    term: Text = Field(description="术语的中文名；中文没有通行说法的，用英文原词")
    en: Text = Field(description="英文原名")
    definition: Text = Field(alias="def", description="一到三句中文，用大白话说清它是什么、在这篇论文里有什么用")


class Written(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄 papers.jsonl 里的 id")
    terms: list[Term] = Field(description="正文里标出、但术语表里没有的术语，每个一项，字段依次是 id、term、en、def；没有就写 []")


JUDGMENT = TypeAdapter(Written)
REASONS: list[str] = []
