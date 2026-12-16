from functools import partial

from checking import Step, field_of, main, problems_against
from schema import JUDGMENT, REASONS


def answer_problems(paper: object, row: object) -> list[str]:
    asked, answer = field_of(paper, "question"), field_of(row, "answer")
    if asked and answer is None:
        return [f"answer：这篇带着摘要筛选的问题，要写出答案：{asked}"]
    if not asked and answer is not None:
        return ["answer：这篇没有摘要筛选的问题，应为 null"]
    return []


if __name__ == "__main__":
    main(Step(partial(problems_against, JUDGMENT), REASONS, own_text="summary", papers_sharing_a_text=1, paper_problems=answer_problems))
