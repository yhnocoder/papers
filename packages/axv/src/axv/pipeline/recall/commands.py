from typing import Any

from axv.pipeline.recall import STAGE
from axv.pipeline.runtime.command import CommandHelp, add_command, shared_options
from axv.pipeline.runtime.step import Flow
from axv.pipeline.tiers import TIER_ORDER

ABSTRACT_PAPERS = """\
a day:
  DATE names the new papers of the arXiv announcement that follows the 14:00
  New York time cutoff on DATE, made that evening or, for a Friday, on Sunday,
  less those withdrawn. A paper the catalog took from Kaggle, which does not
  say when arXiv announced it, counts for DATE if it was submitted from 14:00
  on the weekday before to 14:00 on DATE.
"""
RUN_PAPERS = ABSTRACT_PAPERS + "  Abstract judges them all, and Main text reads the ones Abstract lets in.\n"
MAIN_TEXT_PAPERS = """\
the papers it reads:
  For DATE, the papers that the Abstract step of an earlier run let in: want,
  unsure and cannot judge. That run is the one --from names, or else the
  latest run of DATE whose Abstract step judged every paper. For named papers,
  those papers; --from then lends them the questions its Abstract step left.
  Each agent reads the main text of a paper; the appendix lies beside it, for
  when the main text does not settle the judgment. A paper whose text cannot
  be obtained or converted is not judged, and the summary names it.
"""
IN_OUT_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 in
"""
TIER_EXAMPLE = """\
    2606.05633 out   # withdrawn
    2606.03770 related+
    2606.05315 related
"""
MAIN_TEXT_TIERS_HELP = f"""\
    interested   Main text puts it in Interested: worth a full note
    related      Main text puts it in Related: in scope, but a summary of a
                 sentence or two is enough, or the taste cannot judge it
    out{{run_out}}
  A tier followed by + means that tier or above, in the order
  {TIER_ORDER}: related+ is met by Interested and Related.
  Whether Main text marks a paper a Featured candidate is not compared.
  featured is decided by axv curate, so this command refuses it.
"""
IN_OUT_HELP = """\
    in       it enters Main text: want, unsure or cannot judge
    out      it does not: no
  The tiers are given by later steps, so this command refuses them.
"""
MODEL = f"model in [{STAGE}] of the config"
HELP = {
    "run": CommandHelp(
        summary="judge the papers by their abstracts, then the ones let in by their main text",
        description=(
            "Judge the papers in two steps, one agent for each chunk: Abstract reads the title and abstract of every paper,"
            " and Main text reads the main text of each paper Abstract lets in and gives it a tier. Then sum up the judgments."
            " axv curate goes on from here."
        ),
        papers=RUN_PAPERS,
        expect_example=TIER_EXAMPLE,
        expect_values=MAIN_TEXT_TIERS_HELP.format(run_out="          Abstract judges it no, or Main text finds it out of scope"),
        model=MODEL,
    ),
    "abstract": CommandHelp(
        summary="only the Abstract step: judge the papers by their title and abstract",
        description="Judge every paper by its title and abstract, one agent for each chunk, and sum up the judgments.",
        papers=ABSTRACT_PAPERS,
        expect_example=IN_OUT_EXAMPLE,
        expect_values=IN_OUT_HELP,
        model=MODEL,
    ),
    "main-text": CommandHelp(
        summary="only the Main text step: judge the papers by their main text and give each a tier",
        description="Judge each paper by its main text and give it a tier, one agent for each chunk, and sum up the judgments.",
        papers=MAIN_TEXT_PAPERS,
        expect_example=TIER_EXAMPLE,
        expect_values=MAIN_TEXT_TIERS_HELP.format(run_out="          Main text finds it out of scope"),
        model=MODEL,
    ),
}


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    shared = shared_options(STAGE, "what papers the reader wants, which every step judges by")
    recall = commands.add_parser(STAGE, help="sort the papers with agents: by their abstracts, then by their main text")
    steps = recall.add_subparsers(dest="recall_command", required=True, metavar="COMMAND")
    for name, texts in HELP.items():
        add_command(steps, flow, f"{STAGE} {name}", texts, shared)
