from pathlib import Path

NAME = "recall"
CHECK = "check.py"
GUIDELINE = "guideline.md"
COPIED = Path(".skills") / NAME


def skill_folder() -> Path:
    return Path(__file__).resolve().parent.parent / "skills" / NAME


def packaged_guideline() -> Path:
    return skill_folder() / GUIDELINE
