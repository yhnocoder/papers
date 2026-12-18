from typing import Any

from axv.pipeline.reading import STAGE
from axv.pipeline.reading.step import NOTES, NOTES_FILE
from axv.pipeline.runtime.command import CommandHelp, add_command, shared_options
from axv.pipeline.runtime.step import Flow

PAPERS = """\
the papers it writes about:
  The papers that the Curate step of an earlier run made Featured or
  Interested: for DATE, all of them; with --ids, only those of them, as when
  the notes of a few papers are written again. That run is the one --from
  names, or else the latest run of the same DATE whose Curate step judged
  every paper. Each paper gets an agent of its own, which reads the main text
  that Main text read, sees the figures of its arXiv HTML, which axv obtains
  first, and writes the note: a draft, checked against the paper, then
  revised sentence by sentence and checked again. The note of a Featured
  paper is longer, has 2 to 4 figures and may draw its own and use formulas;
  that of an Interested paper has one figure at most and no formula.
"""


def help_text() -> CommandHelp:
    return CommandHelp(
        summary="after curate: write the note of each Featured and Interested paper",
        description="Write a note, a title and its text, for each paper that Curate made Featured or Interested, one agent for each paper.",
        papers=PAPERS,
        expect_example="",
        expect_values="",
        model="",
        results=(
            f"In {STAGE}/, {NOTES}/ID/ holds the note of each paper with the figures its agent drew, its draft and its process,"
            f" and {NOTES_FILE} holds for each the tier, the title, the figures, the formulas and the new terms for the glossary."
        ),
    )


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    shared = shared_options(STAGE, "who reads the notes and how they are written, which both kinds of agent follow")
    shared.add_argument("--ids", nargs="+", metavar="ID", help="write the notes of only these papers of DATE")
    add_command(commands, flow, STAGE, help_text(), shared)
