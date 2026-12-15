from functools import partial

from checking import Step, main, problems_against
from schema import JUDGMENT, REASONS

if __name__ == "__main__":
    main(Step(partial(problems_against, JUDGMENT), REASONS, own_text="summary_draft", papers_sharing_a_text=10))
