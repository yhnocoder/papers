from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Written(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: Literal["related"] = Field(description="原样照抄 papers.jsonl 里的 id")


JUDGMENT = TypeAdapter(Written)
REASONS: list[str] = []
