import fcntl
import json
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import cast

from axv.common.environment import Environment
from axv.common.web import TIMEOUT, Fetch, Get, Reply

HORIZON = 3600.0
LOOK_AGAIN = 0.1
RECORD = "pacing.json"


@dataclass(frozen=True, slots=True)
class Site:
    host: str
    interval: float
    burst: int = 1
    rest: float = 0.0
    timeout: float = TIMEOUT

    @property
    def pace(self) -> str:
        apart = f"{seconds(self.interval)} apart"
        if self.burst == 1 and not self.rest:
            return apart
        rounds = f"in rounds of {self.burst} with {seconds(self.rest)} of rest after each"
        return f"{rounds}, {apart}" if self.interval else rounds


def seconds(amount: float) -> str:
    return f"{amount:g} second" if amount == 1 else f"{amount:g} seconds"


@dataclass(frozen=True, slots=True)
class Slot:
    free_at: float
    done: int = 0
    busy: bool = False


@dataclass(frozen=True, slots=True)
class Turn:
    site: Site
    start: float

    @property
    def held_until(self) -> float:
        return self.start + self.site.timeout


class Pacing:
    def __init__(self, path: Path, now: Callable[[], datetime], pause: Callable[[float], None]) -> None:
        self.path = path
        self.now = now
        self.pause = pause

    def paced(self, fetch: Fetch, site: Site) -> Get:
        def asked(url: str) -> Reply:
            turn = self.wait_for(site)
            try:
                return fetch(url, site.timeout)
            finally:
                self.finish(turn)

        return asked

    def wait_for(self, site: Site) -> Turn:
        while True:
            taken = self.take(site)
            wait = (taken.start if isinstance(taken, Turn) else taken) - self.now().timestamp()
            if wait > 0:
                self.pause(wait)
            if isinstance(taken, Turn):
                return taken

    def take(self, site: Site) -> Turn | float:
        def book(booked: dict[str, Slot], moment: float) -> Turn | float:
            slot = booked.get(site.host, Slot(moment))
            if slot.busy and slot.free_at > moment:
                return min(slot.free_at, moment + LOOK_AGAIN)
            turn = Turn(site, max(slot.free_at, moment))
            booked[site.host] = Slot(turn.held_until, slot.done, busy=True)
            return turn

        return self.change(book)

    def finish(self, turn: Turn) -> None:
        site = turn.site

        def release(booked: dict[str, Slot], moment: float) -> None:
            slot = booked.get(site.host)
            if slot is None or slot != Slot(turn.held_until, slot.done, busy=True):
                return
            done = slot.done + 1
            ended = done >= site.burst
            free_at = max(turn.start + site.interval, moment + (site.rest if ended else 0.0))
            booked[site.host] = Slot(free_at, 0 if ended else done)

        self.change(release)

    def change[T](self, change: Callable[[dict[str, Slot], float], T]) -> T:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644), "r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            moment = self.now().timestamp()
            booked = believable(handle.read(), moment)
            result = change(booked, moment)
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps({host: asdict(slot) for host, slot in booked.items()}).encode())
        return result


def believable(content: bytes, moment: float) -> dict[str, Slot]:
    try:
        booked: object = json.loads(content)
    except ValueError:
        return {}
    if not isinstance(booked, dict):
        return {}
    kept: dict[str, Slot] = {}
    for host, slot in cast("dict[object, object]", booked).items():
        if isinstance(host, str) and (believed := slot_of(slot, moment)) is not None:
            kept[host] = believed
    return kept


def slot_of(value: object, moment: float) -> Slot | None:
    match value:
        case {"free_at": int() | float() as free_at, "done": int() as done, "busy": bool() as busy} if (
            not isinstance(free_at, bool) and not isinstance(done, bool) and done >= 0 and free_at <= moment + HORIZON
        ):
            return Slot(float(free_at), done, busy)
        case _:
            return None


def pacing_of(environment: Environment) -> Pacing:
    return Pacing(environment.cache / RECORD, environment.now, environment.pause)
