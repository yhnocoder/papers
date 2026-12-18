from checking import Text
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class Translated(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄 papers.jsonl 里的 id")
    abstract_zh: Text = Field(description="这篇摘要的中文译文，一段")


JUDGMENT = TypeAdapter(Translated)
REASONS: list[str] = []
