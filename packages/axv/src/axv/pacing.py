import fcntl
import json
import os
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from axv.environment import Environment
from axv.sites import Site
from axv.web import Get, Reply

HORIZON = 600.0
RECORD = "schedule.json"


class Pacing:
    def __init__(self, path: Path, now: Callable[[], datetime], pause: Callable[[float], None]) -> None:
        self.path = path
        self.now = now
        self.pause = pause

    def paced(self, get: Get, site: Site) -> Get:
        def asked(url: str) -> Reply:
            self.wait_for(site)
            return get(url)

        return asked

    def wait_for(self, site: Site) -> None:
        wait = self.reserve(site) - self.now().timestamp()
        if wait > 0:
            self.pause(wait)

    def reserve(self, site: Site) -> float:
        def book(booked: dict[str, float], moment: float) -> float:
            free_at = max(booked.get(site.host, moment), moment)
            booked[site.host] = free_at + site.interval
            return free_at

        return self.change(book)

    def change[T](self, change: Callable[[dict[str, float], float], T]) -> T:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644), "r+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            moment = self.now().timestamp()
            booked = believable(handle.read(), moment)
            result = change(booked, moment)
            handle.seek(0)
            handle.truncate()
            handle.write(json.dumps(booked).encode())
        return result


def believable(content: bytes, moment: float) -> dict[str, float]:
    try:
        booked: object = json.loads(content)
    except ValueError:
        return {}
    if not isinstance(booked, dict):
        return {}
    kept: dict[str, float] = {}
    for host, free_at in booked.items():  # pyright: ignore[reportUnknownVariableType]
        if isinstance(host, str) and isinstance(free_at, int | float) and not isinstance(free_at, bool) and free_at <= moment + HORIZON:
            kept[host] = float(free_at)
    return kept


def pacing_of(environment: Environment) -> Pacing:
    return Pacing(environment.cache / RECORD, environment.now, environment.pause)
