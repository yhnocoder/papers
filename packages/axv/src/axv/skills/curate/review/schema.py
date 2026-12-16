from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from taste import Text


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")
    why: Text = Field(description="一到两句中文，定这个档位的依据，写明依据的是正文里的哪项事实")


class Featured(Review):
    tier: Literal["featured"] = Field(description="Featured：读完会改变读者的看法或做法，值得细读全文")


class Interested(Review):
    tier: Literal["interested"] = Field(
        description="Interested：值得读一篇完整的笔记，了解它具体怎么做、结果如何；条件是工业级的技术报告、做得扎实且读者用得上，或者思路出乎意料"
    )


class Related(Review):
    tier: Literal["related"] = Field(description="Related：读者看一两句总结就够了")


JUDGMENT = TypeAdapter(Annotated[Featured | Interested | Related, Field(discriminator="tier")])
REASONS: list[str] = []
