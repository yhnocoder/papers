from typing import Any

from axv.pipeline.curate import STAGE
from axv.pipeline.curate.step import PICK, REVIEW, TIERED
from axv.pipeline.runtime.command import CommandHelp, add_command, shared_options
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.tiers import TIER_ORDER

PAPERS = """\
the papers it reads:
  The papers that the Main text step of an earlier run judged: for DATE, all
  of them; for named papers, those papers. That run is the one --from names,
  or else the latest run of the same DATE or papers whose Main text step
  judged every paper. The papers judged Interested go to two agents at once:
  one reads the main text of each Featured candidate and makes it Featured
  or keeps it Interested; the other goes through the rest of Interested one
  by one, reads the main text of those it is unsure of, and makes Featured
  the ones that are. Every other paper keeps the tier Main text gave it. Both
  read the main texts that Main text read, from the work folder of that run.
"""
EXPECT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 featured
    2606.05315 related
"""
EXPECT_VALUES = f"""\
    featured     its final tier is Featured
    interested   its final tier is Interested
    related      its final tier is Related
    out          Main text found it out of scope
  A tier followed by + means that tier or above, in the order
  {TIER_ORDER}: interested+ is met by Featured and Interested.
"""


def help_of(step: Step) -> CommandHelp:
    return CommandHelp(
        summary="after recall: decide which papers are Featured",
        description=(
            "Decide the Featured papers among those a Main text step judged Interested, with two agents at once: one reviews the Featured candidates,"
            " the other judges the rest of Interested one by one. Papers neither makes Featured keep the tier of Main text."
            " Then give every paper its final tier and sum up."
        ),
        papers=PAPERS,
        expect_example=EXPECT_EXAMPLE,
        expect_values=EXPECT_VALUES,
        model=f"model in [{STAGE}] of the config, then {step.model}",
        results=(
            f"In {STAGE}/, the chunk {REVIEW} is the agent that reviews the Featured candidates and {PICK} the one that looks over Interested,"
            f" and {TIERED} holds the final tier of every paper that Main text judged."
        ),
    )


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    add_command(commands, flow, STAGE, help_of(flow.commands[STAGE][0]), shared_options(STAGE, "what makes a paper Featured, which both agents judge by"))
