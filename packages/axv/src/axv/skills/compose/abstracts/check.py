import re
from functools import partial

from checking import Step, field_of, main, problems_against
from schema import JUDGMENT, REASONS

CHINESE = re.compile(r"[㐀-鿿]")


def translation_problems(_paper: object, row: object) -> list[str]:
    text = field_of(row, "abstract_zh")
    if isinstance(text, str) and text.strip() and not CHINESE.search(text):
        return ["abstract_zh 里没有中文"]
    return []


if __name__ == "__main__":
    main(
        Step(
            partial(problems_against, JUDGMENT, tagged=False),
            REASONS,
            own_text="abstract_zh",
            papers_sharing_a_text=1,
            paper_problems=translation_problems,
        )
    )
