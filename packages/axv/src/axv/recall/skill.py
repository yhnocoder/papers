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
FEATURED = "featured"
REVIEW = "review"
PICK = "pick"
STEPS = (ABSTRACT, MAIN_TEXT, FEATURED)
TITLES = {ABSTRACT: "Abstract", MAIN_TEXT: "Main text", FEATURED: "Featured"}
ROLES = {FEATURED: (REVIEW, PICK)}
COMMANDS = {"run": (ABSTRACT, MAIN_TEXT), ABSTRACT: (ABSTRACT,), MAIN_TEXT: (MAIN_TEXT,), FEATURED: (FEATURED,)}


def skills_of(step: str) -> tuple[str, ...]:
    return ROLES.get(step, (step,))


def instructions_key(step: str, skill: str) -> str:
    return "instructions" if skill == step else f"{skill}_instructions"


def packaged_taste() -> Path:
    return SKILLS / TASTE


def packaged_skill(step: str, skill: str) -> Path:
    return SKILLS / step if skill == step else SKILLS / step / skill


def packaged_instructions(step: str, skill: str | None = None) -> Path:
    return packaged_skill(step, skill or step) / INSTRUCTIONS


def kept_folder(kept: Path, step: str, skill: str) -> Path:
    return kept if skill == step else kept / skill


def keep_skill(step: str, skill: str, folder: Path, taste: Path, instructions: Path) -> None:
    shutil.copytree(packaged_skill(step, skill), folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in SHARED:
        shutil.copy(SKILLS / name, folder / name)
    shutil.copy(taste, folder / TASTE)
    shutil.copy(instructions, folder / INSTRUCTIONS)
