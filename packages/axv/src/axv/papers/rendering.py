import importlib
import importlib.util
from collections.abc import Mapping
from dataclasses import dataclass
from types import ModuleType

from axv.common.errors import AxvError

BODY, APPENDIX, REFERENCES = "body", "appendix", "references"
PARTS = (BODY, APPENDIX, REFERENCES)
CONVERSION_PACKAGES = ("bs4", "lxml", "markdownify", "pymupdf")


class ConversionError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Rendering:
    parts: Mapping[str, str]
    counts: Mapping[str, int]


def conversion_module() -> ModuleType:
    if any(importlib.util.find_spec(package) is None for package in CONVERSION_PACKAGES):
        raise AxvError('converting papers needs more packages; install axv with its "papers" extra, written axv[papers]')
    return importlib.import_module("axv.papers.convert")
