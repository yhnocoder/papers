from typing import TYPE_CHECKING

from .grouping import Grouping, group
from .papers import Paper

if TYPE_CHECKING:
    from .abstract import AbstractJudgment, AbstractResult, AbstractRun, abstract
    from .agent import Skill
    from .briefing import write_briefing
    from .day import Day
    from .full_text import FullTextPaper
    from .main_text import MainTextJudgment, MainTextPaper, MainTextResult, MainTextRun, main_text, prepare_main_text
    from .notes import Briefing, BriefingSection, Note, ReadingResult
    from .production import daily
    from .publishing import PublishReport, publish_web
    from .related import RelatedPaper, related_papers
    from .writing import (
        INTERESTED,
        SKIM,
        ReadingPaper,
        ReadingRun,
        ReadingTaskConfig,
        reading,
        write_interested_note,
        write_skim_note,
    )

__all__ = [
    "INTERESTED",
    "SKIM",
    "AbstractJudgment",
    "AbstractResult",
    "AbstractRun",
    "Briefing",
    "BriefingSection",
    "Day",
    "FullTextPaper",
    "Grouping",
    "MainTextJudgment",
    "MainTextPaper",
    "MainTextResult",
    "MainTextRun",
    "Note",
    "Paper",
    "PublishReport",
    "ReadingPaper",
    "ReadingResult",
    "ReadingRun",
    "ReadingTaskConfig",
    "RelatedPaper",
    "Skill",
    "abstract",
    "daily",
    "group",
    "main_text",
    "prepare_main_text",
    "publish_web",
    "reading",
    "related_papers",
    "write_briefing",
    "write_interested_note",
    "write_skim_note",
]


def __getattr__(name: str):
    if name not in __all__:
        raise AttributeError(name)
    from importlib import import_module
    from sys import modules

    for module, exports in (
        ("full_text", ("FullTextPaper",)),
        ("notes", ("Briefing", "BriefingSection", "Note", "ReadingResult")),
        ("day", ("Day",)),
        ("publishing", ("PublishReport", "publish_web")),
        ("related", ("RelatedPaper", "related_papers")),
        (
            "writing",
            (
                "SKIM",
                "INTERESTED",
                "ReadingTaskConfig",
                "ReadingRun",
                "ReadingPaper",
                "reading",
                "write_skim_note",
                "write_interested_note",
            ),
        ),
        ("abstract", ("AbstractJudgment", "AbstractResult", "AbstractRun", "abstract")),
        (
            "main_text",
            ("MainTextPaper", "MainTextJudgment", "MainTextResult", "MainTextRun", "main_text", "prepare_main_text"),
        ),
        ("agent", ("Skill",)),
        ("briefing", ("write_briefing",)),
        ("production", ("daily",)),
    ):
        if name in exports:
            source = import_module(f".{module}", __name__)
            for entry in ("abstract", "main_text"):
                if loaded := modules.get(f"{__name__}.{entry}"):
                    globals()[entry] = getattr(loaded, entry)
            globals().update({attr: getattr(source, attr) for attr in exports})
            return globals()[name]
    raise AttributeError(name)
