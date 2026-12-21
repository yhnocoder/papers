from typing import Any

from axv.pipeline.reading import STAGE
from axv.pipeline.reading.step import NOTED, NOTES, NOTES_FILE
from axv.pipeline.runtime.command import CommandHelp, add_command
from axv.pipeline.runtime.step import Flow

FORMS = """\
  DATE           every paper the current Curate result of DATE made Featured
                 or Interested
  DATE ID ...    these papers of DATE, as when a few notes are written again;
                 the result is the current result of the day with these notes
                 replaced
  ID ... | FILE  papers outside any day, at the latest version the catalog
                 holds, with the tier --as gives them; such a run stays on
                 this machine
  Each paper gets an agent of its own, which reads its main text, sees the
  figures of its arXiv HTML, which axv obtains first, looks terms up in the
  glossary, and writes the note: a draft, checked against the paper, then
  read by a reader who has not seen the paper, revised and checked again.
  The note of a Featured paper is longer, has 2 to 4 figures and may draw its
  own and use formulas; that of an Interested paper has one figure at most
  and no formula.
"""


def help_text() -> CommandHelp:
    return CommandHelp(
        summary="write the note of each Featured and Interested paper",
        description="Write a note, a title and its text, for each paper that Curate made Featured or Interested, one agent for each paper.",
        forms=FORMS,
        results=(
            f"In {STAGE}/, {NOTES}/ID/ holds the note of each paper with the figures its agent drew, its draft and its process,"
            f" and {NOTES_FILE} holds for each the tier, the title, the figures, the formulas and the new terms for the glossary."
        ),
    )


def configure(commands: Any, flow: Flow) -> None:  # noqa: ANN401
    parser = add_command(commands, flow, STAGE, help_text(), "who reads the notes and how they are written, which both kinds of agent follow")
    parser.add_argument("--as", dest="tier", choices=NOTED, help="the tier of papers outside any day, which decides the kind of note")
