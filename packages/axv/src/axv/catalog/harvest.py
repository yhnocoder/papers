from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from axv.catalog.oai import Page
from axv.catalog.record import Record

NEW = "new"
REPLACEMENT = "replacement"
OLDER_VERSION = "version is lower than one the catalog already holds"


@dataclass(slots=True)
class Harvest:
    pages: int = 0
    seen: int = 0
    deleted: int = 0
    records: list[Record] = field(default_factory=list[Record])
    written: dict[str, dict[str, int]] = field(default_factory=dict[str, dict[str, int]])
    invalid: dict[str, list[str]] = field(default_factory=dict[str, list[str]])


def harvested(read: Iterable[Page], held: Mapping[str, set[int]]) -> Harvest:
    result = Harvest()
    found: dict[tuple[str, int], Record] = {}
    for page in read:
        result.pages += 1
        result.seen += page.seen
        result.deleted += page.deleted
        result.invalid.update(page.invalid)
        found.update({(record.id, record.version): record for record in page.records})
    added: set[str] = set()
    for (identifier, version), record in sorted(found.items()):
        known = held.get(identifier, set())
        if version in known:
            continue
        if version < max(known, default=0):
            result.invalid[f"{identifier}v{version}"] = [OLDER_VERSION]
            continue
        kind = REPLACEMENT if known or identifier in added else NEW
        added.add(identifier)
        counts = result.written.setdefault(record.oai_datestamp.isoformat(), {NEW: 0, REPLACEMENT: 0})
        counts[kind] += 1
        result.records.append(record)
    result.written = dict(sorted(result.written.items()))
    return result
