import json
from pathlib import Path
from typing import Any

from support.edits import fields_changed

SAMPLES = Path(__file__).parent.parent / "fixtures" / "kaggle" / "kaggle-arxiv-metadata-2026-samples.jsonl"


def sample_text() -> str:
    return SAMPLES.read_text(encoding="utf-8")


def samples() -> list[dict[str, Any]]:
    return [json.loads(line) for line in sample_text().splitlines()]


def sampled(paper: str, **changes: Any) -> dict[str, Any]:
    (found,) = [item for item in samples() if item["id"] == paper]
    return fields_changed(found, changes) if changes else found


def snapshot_line(item: dict[str, Any]) -> str:
    return json.dumps(item, separators=(",", ":")) + "\n"
