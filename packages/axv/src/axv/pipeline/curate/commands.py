from typing import Any

from axv.pipeline.curate import STAGE
from axv.pipeline.curate.step import PICK, REVIEW, TIERED
from axv.pipeline.runtime.command import CommandHelp, add_command
from axv.pipeline.runtime.step import Flow, Step
from axv.pipeline.tiers import TIER_ORDER

FORMS = f"""\
  DATE           the papers the current Main text result of DATE judged. Those
                 it put in Interested go to two agents at once: {REVIEW} reads
                 the main text of each Featured candidate and makes it
                 Featured or keeps it Interested; {PICK} goes through the rest
                 of Interested one by one, from the abstract and the summary
                 and reason Main text wrote, reads the main text of those it
                 is unsure of, and makes Featured the ones that are. Every
                 other paper keeps the tier Main text gave it
  DATE ID ...    these papers of DATE, judged again; Main text must have put
                 each in Interested, so judge a paper again with axv recall
                 DATE ID first when it did not. The result is the current
                 result of the day with these papers replaced
  ID ... | FILE  papers outside any day, at the latest version the catalog
                 holds, each taken for a Featured candidate and reviewed from
                 its main text; such a run stays on this machine
  The agents read the main texts Main text read, from the work folder of its
  run when this machine has it.
"""
EXPECT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 featured
    2606.05315 related
"""
EXPECT_VALUES = f"""\
    featured     its final tier is Featured
    interested   its final tier is Interested
    skim         its final tier is Skim
    related      its final tier is Related
    out          Main text found it out of scope
  A tier followed by + means that tier or above, in the order
  {TIER_ORDER}: interested+ is met by Featured and Interested.
"""


def help_of(step: Step) -> CommandHelp:
    return CommandHelp(
        summary="decide which Interested papers are Featured",
        description=(
            "Decide the Featured papers among those Main text put in Interested, with two agents at once: one reviews the Featured candidates,"
            " the other looks over the rest of Interested. Papers neither makes Featured keep the tier of Main text."
            " Then give every paper its final tier and sum up. axv reading and axv translate go on from here."
        ),
        forms=FORMS,
        expect_example=EXPECT_EXAMPLE,
        expect_values=EXPECT_VALUES,
        model=f"model in [{STAGE}] of the config, then {step.model}",
        results=(
            f"In {STAGE}/, the chunk {REVIEW} is the agent that reviews the Featured candidates and {PICK} the one that looks over Interested,"
            f" and {TIERED} holds the final tier of every paper that Main text judged."
        ),
    )


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    add_command(commands, flow, STAGE, help_of(flow.commands[STAGE][0]), "what makes a paper Featured, which both agents judge by")
