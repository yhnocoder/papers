from contextlib import nullcontext
from datetime import date, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import duckdb
from pydantic import BaseModel

from .config import VERSION, directory, settings
from .harvest import HarvestDraft, HarvestReport
from .remote import Remote
from .store import Manifest, Part, Scope, atomic, digest, inspect_part, save_manifest, snapshot, write_part, writing


class Transfer(BaseModel):
    version: str = VERSION
    dry_run: bool
    files: list[str]
    bytes: int
    reused: int
    changed: bool


class PullReport(Transfer):
    @property
    def downloaded_files(self) -> int:
        return 0 if self.dry_run else len(self.files)

    @property
    def downloaded_bytes(self) -> int:
        return 0 if self.dry_run else self.bytes


class PushReport(Transfer):
    pass


class Status(BaseModel):
    version: str = VERSION
    folder: Path
    checked_at: datetime | None = None
    next_from: date | None = None
    latest: date | None = None
    files: int = 0
    papers: int = 0
    versions: int = 0
    last_harvest: dict | None = None
    remote: dict | None = None


def local_manifest(folder: Path) -> Manifest | None:
    path = folder / "catalog.json"
    return Manifest.model_validate_json(path.read_bytes()) if path.exists() else None


def require_append(before: Manifest | None, after: Manifest) -> None:
    if not before:
        return
    if before.scope != after.scope or before.files != after.files[: len(before.files)]:
        raise ValueError("Catalog histories diverged. Check the date version and scope.")
    if after.next_from < before.next_from or (
        before.checked_at and (not after.checked_at or after.checked_at < before.checked_at)
    ):
        raise ValueError("Catalog progress would move backwards")


def missing_parts(folder: Path, local: Manifest | None, target: Manifest) -> list[Part]:
    require_append(local, target)
    known = {p.path for p in local.files} if local else set()
    missing = []
    for part in target.files:
        path = folder / part.path
        if path.is_file() and path.stat().st_size == part.bytes and (part.path in known or digest(path) == part.sha256):
            continue
        missing.append(part)
    return missing


def status(*, remote: bool = False, root: Path | None = None) -> Status:
    folder = directory(root)
    result = Status(folder=folder)
    local = local_manifest(folder)
    if local:
        result.files = len(local.files)
        result.checked_at = local.checked_at
        result.next_from = local.next_from
        result.last_harvest = local.last_harvest
        paths = [str(folder / p.path) for p in local.files]
        with duckdb.connect() as db:
            stats = db.execute(
                "select count(distinct id),count(*),max(oai_datestamp) from read_parquet(?)", [paths]
            ).fetchone()
        assert stats is not None
        result.papers, result.versions, result.latest = stats
    if remote:
        target, _ = Remote().current()
        needed = missing_parts(folder, local, target)
        result.remote = {
            "files": len(target.files),
            "checked_at": target.checked_at,
            "next_from": target.next_from,
            "missing": [p.path for p in needed],
            "bytes": sum(p.bytes for p in needed),
            "last_harvest": target.last_harvest,
        }
    return result


def pull(*, root: Path | None = None, dry_run: bool = False) -> PullReport:
    folder = directory(root)
    remote = Remote()
    with nullcontext() if dry_run else writing(folder):
        target, _ = remote.current()
        local = local_manifest(folder)
        parts = missing_parts(folder, local, target)
        report = PullReport(
            dry_run=dry_run,
            files=[p.path for p in parts],
            bytes=sum(p.bytes for p in parts),
            reused=len(target.files) - len(parts),
            changed=target != local or bool(parts),
        )
        if not dry_run:
            for part in parts:
                with atomic(folder / part.path) as tmp:
                    remote.download(part, tmp)
                    if inspect_part(tmp, part.path) != part:
                        raise ValueError(f"Download failed verification: {part.path}")
            if target != local:
                save_manifest(folder, target)
    return report


def verify(folder: Path, manifest: Manifest) -> None:
    paths = []
    for part in manifest.files:
        path = folder / part.path
        if inspect_part(path, part.path) != part:
            raise ValueError(f"File changed: {path}")
        paths.append(str(path))
    with duckdb.connect() as db:
        stats = db.execute(
            """
            select count(*) - count(distinct (id,version)),
                   count(*) filter(where not list_has_any(cats,?) or first_submitted < ?)
            from read_parquet(?)
        """,
            [sorted(manifest.scope.categories), manifest.scope.start, paths],
        ).fetchone()
    if stats != (0, 0):
        raise ValueError(f"Duplicate versions or out-of-scope papers: {stats}")


def push(*, root: Path, dry_run: bool = False) -> PushReport:
    folder = directory(root)
    target, _ = snapshot(root)
    if target.scope != Scope.model_validate(settings()):
        raise ValueError("Local catalog scope differs from axv.toml")
    verify(folder, target)
    remote = Remote(write=not dry_run)
    before, etag = remote.manifest() or (None, None)
    require_append(before, target)
    reused = len(before.files) if before else 0
    parts = target.files[reused:]
    if not dry_run and before != target:
        for part in parts:
            remote.upload(part, folder / part.path)
        remote.commit(target, etag)
    return PushReport(
        dry_run=dry_run,
        files=[p.path for p in parts],
        bytes=sum(p.bytes for p in parts),
        reused=reused,
        changed=before != target,
    )


def stage(draft: HarvestDraft, folder: Path) -> tuple[Manifest, HarvestReport]:
    report = draft.report.model_copy()
    if report.version != VERSION or not report.checked_at:
        raise ValueError("Incomplete harvest or incompatible catalog version")
    files = draft.base.files.copy()
    if draft.records:
        report.file = f"data/{report.checked_at:%Y%m%dT%H%M%SZ}-{uuid4().hex}.parquet"
        files.append(write_part(folder, report.file, [row.model_dump() for row in draft.records]))
    after = Manifest(
        scope=draft.base.scope,
        checked_at=report.checked_at,
        next_from=report.next_from,
        files=files,
        last_harvest=report.model_dump(mode="json"),
    )
    require_append(draft.base, after)
    return after, report


def save_local(draft: HarvestDraft) -> HarvestReport:
    if draft.folder is None or draft.etag is not None:
        raise ValueError("Expected a local harvest")
    with writing(draft.folder):
        if local_manifest(draft.folder) != draft.base:
            raise ValueError("Local catalog changed after harvest")
        after, report = stage(draft, draft.folder)
        save_manifest(draft.folder, after)
    return report


def publish(draft: HarvestDraft) -> HarvestReport:
    if draft.folder is not None or not draft.etag:
        raise ValueError("Cannot publish local or replayed data")
    remote = Remote(write=True)
    with TemporaryDirectory() as tmp:
        after, report = stage(draft, Path(tmp))
        if report.file:
            remote.upload(after.files[-1], Path(tmp) / report.file)
        remote.commit(after, draft.etag)
    return report
