import shutil
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills" / "recall"
SHARED = ("checking.py", "taste.py")
TASTE = "taste.md"
INSTRUCTIONS = "instructions.md"
CHECK = "check.py"
COPIED = Path(".skills") / "recall"
ABSTRACT = "abstract"
MAIN_TEXT = "main-text"
STEPS = (ABSTRACT, MAIN_TEXT)
TITLES = {ABSTRACT: "Abstract", MAIN_TEXT: "Main text"}
COMMANDS = {"run": (ABSTRACT, MAIN_TEXT), ABSTRACT: (ABSTRACT,), MAIN_TEXT: (MAIN_TEXT,)}


def packaged_taste() -> Path:
    return SKILLS / TASTE


def packaged_instructions(step: str) -> Path:
    return SKILLS / step / INSTRUCTIONS


def keep_skill(step: str, folder: Path, taste: Path, instructions: Path) -> None:
    shutil.copytree(SKILLS / step, folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in SHARED:
        shutil.copy(SKILLS / name, folder / name)
    shutil.copy(taste, folder / TASTE)
    shutil.copy(instructions, folder / INSTRUCTIONS)
