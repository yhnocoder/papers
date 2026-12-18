from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from axv.common.errors import AxvError

VERSION = "version"


class VersionError(AxvError):
    pass


def recorded_versions(rows: Iterable[Mapping[str, Any]], step: str, run: Path, again: str) -> dict[str, int]:
    listed = list(rows)
    if unrecorded := [row["id"] for row in listed if VERSION not in row]:
        raise VersionError(
            f"the {step} step of {run} does not record which version of each paper it read, {unrecorded[0]} among them,"
            f" because an earlier axv ran it; run it again with {again}"
        )
    return {row["id"]: row[VERSION] for row in listed if row[VERSION] is not None}
