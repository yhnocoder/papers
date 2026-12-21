from typing import Any

from axv.pipeline.recall import STAGE
from axv.pipeline.runtime.command import CommandHelp, add_command
from axv.pipeline.runtime.step import Flow
from axv.pipeline.tiers import TIER_ORDER

FORMS = """\
  DATE           the new papers of the batch of DATE, less those withdrawn:
                 Abstract judges them all, and Main text reads the ones it
                 lets in, with the question it left on each
  DATE ID ...    these papers of the batch, judged again; the result is the
                 current result of the day with these papers replaced
  ID ... | FILE  papers outside any day, at the latest version the catalog
                 holds, to try them; such a run stays on this machine
  --step abstract runs Abstract alone. --step main-text runs Main text alone:
  for DATE it reads the papers that the current Abstract result of DATE lets
  in; papers outside any day are read as if Abstract let them in with no
  question.
  A paper the catalog took from Kaggle, which does not say when arXiv
  announced it, counts for DATE if it was submitted from 14:00 New York time
  on the second weekday before DATE to 14:00 on the weekday before.
  The agents of Main text read the main text of each of their papers, with
  the appendix beside it for when the main text does not settle the
  judgment. A paper whose text cannot be obtained or converted is not
  judged, and the summary names it.
"""
EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 related+
    2606.05315 related
"""
VALUES = f"""\
    interested   Main text puts it in Interested: worth a full note
    related      Main text puts it in Related: in scope, but a summary of a
                 sentence or two is enough, or the taste cannot judge it
    out          Abstract judges it no, or Main text finds it out of scope
    in           with --step abstract only: it enters Main text (want,
                 unsure or cannot judge)
  A tier followed by + means that tier or above, in the order
  {TIER_ORDER}: related+ is met by Interested and Related.
  With --step abstract, a paper is expected in or out; the tiers are given by
  Main text. Whether Main text marks a paper a Featured candidate is not
  compared, and featured is decided by axv curate, so this command refuses it.
"""
HELP = CommandHelp(
    summary="sort the papers of DATE: by abstract, then by main text",
    description=(
        "Judge the papers in two steps, one agent for each chunk: Abstract reads the title and abstract of every paper,"
        " and Main text reads the main text of each paper Abstract lets in and puts it in Interested, in Related or out of scope,"
        " naming some of Interested Featured candidates. Then sum up the judgments. axv curate goes on from here."
    ),
    forms=FORMS,
    expect_example=EXAMPLE,
    expect_values=VALUES,
    model=f"model in [{STAGE}] of the config",
)


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    add_command(commands, flow, STAGE, HELP, "what papers the reader wants, which both steps judge by")
