from collections.abc import Mapping
from dataclasses import dataclass

from axv.catalog.store import STATE, strangers
from axv.common.errors import AxvError


class SyncError(AxvError):
    pass


@dataclass(frozen=True, slots=True)
class Pull:
    missing: dict[str, int]
    present: int
    only_local: list[str]
    state: bool


@dataclass(frozen=True, slots=True)
class Push:
    missing: dict[str, int]
    present: int


def require_agreement(remote: Mapping[str, int], local: Mapping[str, int], place: str) -> None:
    if found := strangers(remote):
        raise SyncError(f"{place} holds files that do not belong to a catalog: {', '.join(found)}")
    differing = sorted(name for name, size in remote.items() if name in local and local[name] != size)
    if differing:
        raise SyncError(f"these files differ between {place} and the local folder, though a data file never changes: {', '.join(differing)}")


def push_plan(local: Mapping[str, int], remote: Mapping[str, int], place: str, folder: str) -> Push:
    if not local:
        raise SyncError(f"{folder} holds no catalog")
    require_agreement(remote, local, place)
    lacking = sorted(name for name in remote if name != STATE and name not in local)
    if lacking:
        raise SyncError(f"{folder} lacks files that {place} holds, so it is not the whole catalog: {', '.join(lacking)}. Run axv catalog pull first")
    missing = {name: size for name, size in sorted(local.items()) if name not in remote}
    return Push(missing, len(local) - len(missing))


def pull_plan(remote: Mapping[str, int], local: Mapping[str, int], place: str) -> Pull:
    if not remote:
        raise SyncError(f"{place} holds no catalog")
    require_agreement(remote, local, place)
    missing = {name: size for name, size in sorted(remote.items()) if name != STATE and name not in local}
    present = sum(1 for name in remote if name in local)
    return Pull(missing, present, sorted(name for name in local if name not in remote), STATE in remote)
