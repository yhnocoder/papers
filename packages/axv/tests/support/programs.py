import json
import shlex
import sys
from pathlib import Path
from typing import Any

from support.boundary import watch

FAKES = Path(__file__).parent / "fakes"
TESTS = Path(__file__).parents[1]


def faked(programs: Path, name: str, plan: dict[str, list[Any]]) -> Path:
    programs.mkdir(parents=True, exist_ok=True)
    launcher = programs / name
    told = {"PYTHONPATH": TESTS, "FAKE_RECORDS": programs, "FAKE_NAME": name}
    settings = " ".join(f"{variable}={shlex.quote(str(value))}" for variable, value in told.items())
    launcher.write_text(f'#!/bin/sh\n{settings} exec {shlex.quote(sys.executable)} -B {shlex.quote(str(FAKES / f"{name}.py"))} "$@"\n')
    launcher.chmod(0o755)
    (programs / f"{name}.plan.json").write_text(json.dumps(plan))
    (programs / f"{name}.calls.jsonl").write_text("")
    watch(programs / "unprepared")
    return launcher


def calls_of(programs: Path, name: str) -> list[dict[str, Any]]:
    return [json.loads(line) for line in (programs / f"{name}.calls.jsonl").read_text().splitlines()]
