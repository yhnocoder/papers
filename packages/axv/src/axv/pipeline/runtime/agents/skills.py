import shutil
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[3] / "skills"
SHARED = ("checking.py",)
TASTE = "taste.md"
INSTRUCTIONS = "instructions.md"
CHECK = "check.py"
SKILL_FILE = "SKILL.md"
COPIED = ".skills"


def copied_skill(stage: str) -> Path:
    return Path(COPIED) / stage


def packaged_taste(stage: str) -> Path:
    return SKILLS / stage / TASTE


def packaged_skill(stage: str, skill: str) -> Path:
    return SKILLS / stage / skill


def packaged_instructions(stage: str, skill: str) -> Path:
    return packaged_skill(stage, skill) / INSTRUCTIONS


def shared_by_skills(stage: str) -> list[Path]:
    return sorted(path for path in (SKILLS / stage).iterdir() if path.is_file())


def keep_skill(stage: str, skill: str, folder: Path, taste: Path | None, instructions: Path) -> None:
    shutil.copytree(packaged_skill(stage, skill), folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in SHARED:
        shutil.copy(SKILLS / name, folder / name)
    for path in shared_by_skills(stage):
        shutil.copy(path, folder / path.name)
    if taste is not None:
        shutil.copy(taste, folder / TASTE)
    shutil.copy(instructions, folder / INSTRUCTIONS)
