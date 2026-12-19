import importlib
import importlib.util
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, cast

from axv.common.errors import AxvError
from axv.pipeline.compose.day import Day
from axv.pipeline.tiers import FEATURED_TIER, INTERESTED, TIERS

EDITION = "edition"
EDITION_FILE = "edition.json"
EDITION_PACKAGES = ("pymupdf", "resvg_py", "py_mini_racer", "pylatexenc")


@dataclass(frozen=True, slots=True)
class Composed:
    tiers: Mapping[str, str]
    feedback_seq: int
    guides: Mapping[str, str | None]
    abstracts_zh: Mapping[str, str]
    term_ids: Mapping[str, str]
    glossary: Mapping[str, Mapping[str, str]]
    sources: Mapping[str, list[str]]
    built_at: datetime


@dataclass(frozen=True, slots=True)
class Caches:
    papers: Path
    renderings: Path


def assembler() -> Callable[[Day, Composed, Path, Caches], dict[str, Any]]:
    if any(importlib.util.find_spec(package) is None for package in EDITION_PACKAGES):
        raise AxvError('putting an edition together needs more packages; install axv with its "papers" extra, written axv[papers]')
    return cast("Callable[[Day, Composed, Path, Caches], dict[str, Any]]", importlib.import_module("axv.pipeline.compose.edition").assemble)


def described(edition: Mapping[str, Any], folder: Path) -> dict[str, Any]:
    tiers = [paper["tier"] for paper in edition["papers"]]
    return {
        "path": str(folder),
        "papers": len(tiers),
        "by_tier": {tier: tiers.count(tier) for tier in TIERS},
        "feedback_seq": edition["feedback_seq"],
        "terms": len(edition["terms"]),
        "figures": sum(len(paper[tier]["note"]["figures"]) for paper in edition["papers"] for tier in (FEATURED_TIER, INTERESTED) if paper[tier]),
    }
