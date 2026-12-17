from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from taste import Text


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")


class Featured(Review):
    why: Text = Field(description="一到两句中文：读者要改的是哪个做法或判断、改成什么，以及正文里支撑这个改变的事实")
    tier: Literal["featured"] = Field(description="Featured：同时满足 featured.md 的三条")


class Interested(Review):
    why: Text = Field(description="一到两句中文：不满足 featured.md 三条中的哪一条，以及依据是正文里的哪项事实")
    tier: Literal["interested"] = Field(description="保持 Interested：有一条不满足")


JUDGMENT = TypeAdapter(Annotated[Featured | Interested, Field(discriminator="tier")])
REASONS: list[str] = []
