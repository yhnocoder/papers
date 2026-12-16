from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from taste import Text


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")


class Picked(Pick):
    why: Text = Field(description="一到两句中文，定为 Featured 的依据，写明依据的是正文里的哪项事实")
    tier: Literal["featured"] = Field(description="挑出来了：读过正文，够 Featured")


class Kept(Pick):
    why: None = Field(description="没挑出来的不写依据，为 null")
    tier: Literal["interested"] = Field(description="没挑出来：保持 Interested")


JUDGMENT = TypeAdapter(Annotated[Picked | Kept, Field(discriminator="tier")])
REASONS: list[str] = []
