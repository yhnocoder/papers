import json
from collections.abc import Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from axv.pipeline.runtime.runs import json_text, read_jsonl, write_whole

ATTEMPTS_FILE = "attempts.jsonl"
INVOCATIONS_FILE = "invocations.json"
USAGE_FIELDS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens", "cost_usd")


@dataclass(frozen=True, slots=True)
class Attempt:
    chunk: str
    number: int
    invocation: int
    started_at: str
    status: str
    seconds: float
    passed: bool
    problems: list[str]
    outside: list[str]
    log: str
    detail: str
    blocker: str = ""
    usage: dict[str, float] = field(default_factory=dict[str, float])
    session: str = ""


def read_attempts(result: Path) -> list[Attempt]:
    path = result / ATTEMPTS_FILE
    return [Attempt(**row) for row in read_jsonl(path)] if path.exists() else []


def record_attempt(result: Path, attempt: Attempt) -> None:
    with (result / ATTEMPTS_FILE).open("a", encoding="utf-8") as attempts:
        attempts.write(json.dumps(asdict(attempt), ensure_ascii=False) + "\n")


def read_invocations(result: Path) -> list[dict[str, Any]]:
    path = result / INVOCATIONS_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def write_invocations(result: Path, invocations: Sequence[dict[str, Any]]) -> None:
    write_whole(result / INVOCATIONS_FILE, json_text(list(invocations)))


def usage_total(attempts: Sequence[Attempt]) -> dict[str, float]:
    return {name: round(sum(each.usage.get(name, 0) for each in attempts), 6) for name in USAGE_FIELDS}
