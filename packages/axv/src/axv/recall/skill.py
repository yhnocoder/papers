import shutil
from collections.abc import Sequence
from pathlib import Path

SKILLS = Path(__file__).resolve().parent.parent / "skills"
SHARED = ("checking.py", "taste.py")
TASTE = "taste.md"
INSTRUCTIONS = "instructions.md"
CHECK = "check.py"
RECALL = "recall"
CURATE = "curate"
ABSTRACT = "abstract"
MAIN_TEXT = "main-text"
REVIEW = "review"
PICK = "pick"
STEPS = (ABSTRACT, MAIN_TEXT, CURATE)
STAGES = {ABSTRACT: RECALL, MAIN_TEXT: RECALL, CURATE: CURATE}
TITLES = {ABSTRACT: "Abstract", MAIN_TEXT: "Main text", CURATE: "Curate"}
ROLES = {CURATE: (REVIEW, PICK)}
RECALL_COMMANDS = {"run": (ABSTRACT, MAIN_TEXT), ABSTRACT: (ABSTRACT,), MAIN_TEXT: (MAIN_TEXT,)}
COMMANDS = {**{f"{RECALL} {name}": steps for name, steps in RECALL_COMMANDS.items()}, CURATE: (CURATE,)}


def title_of(step: str) -> str:
    return TITLES.get(step, step.capitalize())


def command_of(steps: Sequence[str]) -> str | None:
    return next((f"axv {name}" for name, chosen in COMMANDS.items() if list(chosen) == list(steps)), None)


def role_of(chunk: str) -> str:
    return chunk.split("-", 1)[0]


def skills_of(step: str) -> tuple[str, ...]:
    return ROLES.get(step, (step,))


def copied_skill(step: str) -> Path:
    return Path(".skills") / STAGES[step]


def instructions_key(step: str, skill: str) -> str:
    return "instructions" if skill == step else f"{skill}_instructions"


def packaged_taste() -> Path:
    return SKILLS / TASTE


def packaged_skill(step: str, skill: str) -> Path:
    return SKILLS / STAGES[step] / skill


def packaged_instructions(step: str, skill: str | None = None) -> Path:
    return packaged_skill(step, skill or step) / INSTRUCTIONS


def shared_by_skills(step: str) -> list[Path]:
    return sorted(path for path in (SKILLS / STAGES[step]).iterdir() if path.is_file())


def kept_folder(kept: Path, step: str, skill: str) -> Path:
    return kept if skill == step else kept / skill


def keep_skill(step: str, skill: str, folder: Path, taste: Path, instructions: Path) -> None:
    shutil.copytree(packaged_skill(step, skill), folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in SHARED:
        shutil.copy(SKILLS / name, folder / name)
    for path in shared_by_skills(step):
        shutil.copy(path, folder / path.name)
    shutil.copy(taste, folder / TASTE)
    shutil.copy(instructions, folder / INSTRUCTIONS)
