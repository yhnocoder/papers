from typing import Annotated, Literal

from checking import field_of
from pydantic import BaseModel, ConfigDict, Discriminator, Field, Tag, TypeAdapter
from taste import Text


class Pick(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="原样照抄输入里的 id")


class Featured(Pick):
    read_main_text: Literal[True] = Field(description="定为 Featured 的论文都读过正文，为 true")
    why: Text = Field(description="一到两句中文：读者要改的是哪个做法或判断、改成什么，以及正文里支撑这个改变的事实")
    tier: Literal["featured"] = Field(description="Featured：读过正文，同时满足 featured.md 的三条")


class KeptAfterReading(Pick):
    read_main_text: Literal[True] = Field(description="读过正文，为 true")
    why: Text = Field(description="一到两句中文：不满足 featured.md 三条中的哪一条，以及依据是正文里的哪项事实")
    tier: Literal["interested"] = Field(description="保持 Interested：读过正文，有一条不满足")


class KeptUnread(Pick):
    read_main_text: Literal[False] = Field(description="没读正文，为 false")
    why: Text = Field(description="一到两句中文：从标题、摘要、总结和理由看出它不满足哪一条，以及依据是其中的哪项事实")
    tier: Literal["interested"] = Field(description="保持 Interested：不读正文已能看出有一条不满足")


KINDS: dict[tuple[object, object], str] = {("featured", True): "featured", ("interested", True): "kept_after_reading", ("interested", False): "kept_unread"}


def kind_of(row: object) -> str | None:
    read = field_of(row, "read_main_text")
    return KINDS.get((field_of(row, "tier"), read)) if isinstance(read, bool) else None


JUDGMENT = TypeAdapter(
    Annotated[
        Annotated[Featured, Tag("featured")] | Annotated[KeptAfterReading, Tag("kept_after_reading")] | Annotated[KeptUnread, Tag("kept_unread")],
        Discriminator(
            kind_of,
            custom_error_type="read_and_tier",
            custom_error_message=(
                "read_main_text 要写 true 或 false，并和 tier 对上："
                "读过正文（true）的，tier 是 featured 或 interested；没读正文（false）的，tier 只能是 interested"
            ),
        ),
    ]
)
REASONS: list[str] = []
