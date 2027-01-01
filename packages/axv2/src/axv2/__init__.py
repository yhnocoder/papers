import os
from typing import TYPE_CHECKING

from .grouping import Grouping, group
from .papers import Paper

os.environ.setdefault("PREFECT_SERVER_CONCURRENCY_LEASE_STORAGE", "prefect.server.concurrency.lease_storage.filesystem")
os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("PREFECT_SERVER_ANALYTICS_ENABLED", "false")

if TYPE_CHECKING:
    from .abstract import AbstractJudgment, AbstractResult, AbstractRun, abstract
    from .agent import ASTRA, FLASH, OPUS, SONNET, Model, Skill
    from .briefing import write_briefing
    from .day import Day, DayRevision, PublishConflict
    from .diff import DayDiff, NoteDiff
    from .featured import feature, publish_featured
    from .full_text import FullTextPaper
    from .main_text import MainTextJudgment, MainTextPaper, MainTextResult, MainTextRun, main_text, prepare_main_text
    from .notes import Briefing, BriefingSection, Note, ReadingResult
    from .production import daily
    from .publishing import PublishReport, publish_web
    from .related import RelatedPaper, related_papers
    from .translation import translate
    from .writing import (
        FEATURED,
        INTERESTED,
        SKIM,
        ReadingPaper,
        ReadingRun,
        ReadingTaskConfig,
        reading,
        revalidate_reading,
        write_featured_note,
        write_interested_note,
        write_skim_note,
    )
    from .writing.feature import feature_flow

__all__ = [
    "ASTRA",
    "FEATURED",
    "FLASH",
    "INTERESTED",
    "OPUS",
    "SKIM",
    "SONNET",
    "AbstractJudgment",
    "AbstractResult",
    "AbstractRun",
    "Briefing",
    "BriefingSection",
    "Day",
    "DayDiff",
    "DayRevision",
    "FullTextPaper",
    "Grouping",
    "MainTextJudgment",
    "MainTextPaper",
    "MainTextResult",
    "MainTextRun",
    "Model",
    "Note",
    "NoteDiff",
    "Paper",
    "PublishConflict",
    "PublishReport",
    "ReadingPaper",
    "ReadingResult",
    "ReadingRun",
    "ReadingTaskConfig",
    "RelatedPaper",
    "Skill",
    "abstract",
    "daily",
    "feature",
    "feature_flow",
    "group",
    "main_text",
    "prepare_main_text",
    "publish_featured",
    "publish_web",
    "reading",
    "related_papers",
    "revalidate_reading",
    "translate",
    "write_briefing",
    "write_featured_note",
    "write_interested_note",
    "write_skim_note",
]


def __getattr__(name: str):
    if name not in __all__:
        raise AttributeError(name)
    from importlib import import_module
    from sys import modules

    for module, exports in (
        ("featured", ("feature", "publish_featured")),
        ("writing.feature", ("feature_flow",)),
        ("full_text", ("FullTextPaper",)),
        ("notes", ("Briefing", "BriefingSection", "Note", "ReadingResult")),
        ("day", ("Day", "DayRevision", "PublishConflict")),
        ("diff", ("DayDiff", "NoteDiff")),
        ("publishing", ("PublishReport", "publish_web")),
        ("related", ("RelatedPaper", "related_papers")),
        (
            "writing",
            (
                "SKIM",
                "FEATURED",
                "INTERESTED",
                "ReadingTaskConfig",
                "ReadingRun",
                "ReadingPaper",
                "reading",
                "revalidate_reading",
                "write_skim_note",
                "write_featured_note",
                "write_interested_note",
            ),
        ),
        ("abstract", ("AbstractJudgment", "AbstractResult", "AbstractRun", "abstract")),
        (
            "main_text",
            ("MainTextPaper", "MainTextJudgment", "MainTextResult", "MainTextRun", "main_text", "prepare_main_text"),
        ),
        ("agent", ("ASTRA", "FLASH", "OPUS", "SONNET", "Model", "Skill")),
        ("briefing", ("write_briefing",)),
        ("translation", ("translate",)),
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
