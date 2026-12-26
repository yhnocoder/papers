from collections.abc import Iterable
from datetime import UTC, date, datetime
from pathlib import Path
from uuid import uuid4

import duckdb
from pydantic import BaseModel, Field

from . import oai
from .config import VERSION, directory, settings
from .records import Row
from .remote import Remote
from .store import Manifest, Scope, snapshot


class HarvestReport(BaseModel):
    version: str = VERSION
    requested_from: date
    next_from: date
    pages: int = 0
    seen: int = 0
    deleted: int = 0
    duplicates: int = 0
    written: dict[str, dict[str, int]] = Field(default_factory=dict)
    checked_at: datetime | None = None
    file: str | None = None


class HarvestDraft(BaseModel):
    base: Manifest
    folder: Path | None
    etag: str | None
    records: list[Row]
    report: HarvestReport


class HarvestPlan(BaseModel):
    version: str = VERSION
    target: str
    requested_from: date
    dry_run: bool = True


def harvest(
    *,
    root: Path | None = None,
    pages: Iterable[bytes | Path] | None = None,
    dry_run: bool = False,
    archive: Path | None = None,
) -> HarvestDraft | HarvestPlan:
    folder = None
    etag = None
    if root is None:
        if pages is not None:
            raise ValueError("Replay requires an explicit local root")
        remote = Remote()
        base, etag = remote.current()
        if base.scope != Scope.model_validate(settings()):
            raise ValueError("Remote catalog scope differs from axv.toml")
        if dry_run:
            return HarvestPlan(target=f"{remote.bucket}/{VERSION}", requested_from=base.next_from)
        known = remote.index(base)
    else:
        folder = directory(root)
        if folder == directory():
            raise ValueError("Local harvest requires a separate experiment directory")
        base, paths = snapshot(root)
        if dry_run:
            return HarvestPlan(target=str(folder), requested_from=base.next_from)

        with duckdb.connect() as db:
            index = db.execute("select id, list(version) from read_parquet(?) group by id", [paths]).fetchall()
        known = {identifier: set(versions) for identifier, versions in index}

    report = HarvestReport(requested_from=base.next_from, next_from=base.next_from)
    found = {}
    if pages is None and archive is None:
        archive = (folder or directory()) / "responses" / uuid4().hex
    for day, elements in oai.pages(base.next_from, base.scope, pages, archive):
        if report.pages == 0:
            if day < base.next_from:
                raise ValueError("OAI cursor moved backwards")
            report.next_from = day
        report.pages += 1
        for element in elements:
            report.seen += 1
            if oai.deleted(element):
                report.deleted += 1
                continue
            try:
                row = oai.record_from(element, base.scope)
            except (ValueError, KeyError, AttributeError, TypeError) as error:
                name = element.findtext(f"{oai.OAI}header/{oai.OAI}identifier")
                raise ValueError(f"Invalid OAI record {name} on page {report.pages}: {error}") from error
            if row is None:
                continue
            versions = known.get(row.id, set())
            if row.version in versions:
                report.duplicates += 1
                continue
            if versions and row.version < max(versions):
                raise ValueError(f"Version predates known versions: {row.name}")
            key = row.id, row.version
            if key in found:
                if row != found[key]:
                    raise ValueError(f"Conflicting metadata for {row.name}")
                report.duplicates += 1
            found[key] = row
    records = [found[key] for key in sorted(found)]
    for row in records:
        counts = report.written.setdefault(row.oai_datestamp.isoformat(), {"new": 0, "replacement": 0})
        counts["replacement" if row.id in known else "new"] += 1
        known.setdefault(row.id, set()).add(row.version)
    report.checked_at = datetime.now(UTC)
    return HarvestDraft(base=base, folder=folder, etag=etag, records=records, report=report)
