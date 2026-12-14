from collections.abc import Mapping
from dataclasses import dataclass

from axv.errors import AxvError

BODY, APPENDIX, REFERENCES = "body", "appendix", "references"
PARTS = (BODY, APPENDIX, REFERENCES)


class ConversionError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Rendering:
    parts: Mapping[str, str]
    counts: Mapping[str, int]
