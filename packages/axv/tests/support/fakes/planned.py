import json
import os
import sys
from pathlib import Path
from typing import Any

UNPREPARED = 97
RECORDS = Path(os.environ["FAKE_RECORDS"])
NAME = os.environ["FAKE_NAME"]


def called(call: dict[str, Any]) -> None:
    with (RECORDS / f"{NAME}.calls.jsonl").open("a") as calls:
        calls.write(json.dumps(call) + "\n")


def planned_answer(key: str, asked: str) -> dict[str, Any]:
    held = RECORDS / f"{NAME}.plan.json"
    plan = json.loads(held.read_text())
    answers = plan.get(key)
    if not answers:
        with (RECORDS / "unprepared").open("a") as problems:
            problems.write(f"{NAME} was asked {asked}, for which the plan holds no answer\n")
        sys.exit(UNPREPARED)
    answer = answers.pop(0)
    held.write_text(json.dumps(plan))
    return answer if isinstance(answer, dict) else {"judged": answer}


def written(folder: Path, files: dict[str, str]) -> None:
    for name, content in files.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(content)
