import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from prefect.cache_policies import INPUTS
from prefect.futures import wait

from .agent import MissingOutput, Model, Skill, run_agent

SKILLS = Path(__file__).parent / "skills"
JUDGMENT_CACHE = INPUTS - "timeout" - "fallback"


def check(folder: Path, *args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-B", "-s", "-m", "skill.check", *args],
        cwd=folder,
        check=False,
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode:
        raise ValueError(result.stderr or result.stdout or "Skill check failed")


def freeze(skill: Skill | None, stage: str) -> Skill:
    chosen = Skill.load(SKILLS / stage) if skill is None else Skill(files=skill.files)
    required = {"instructions.md", "schema.py", "taste.py", "taste.md", "check.py"}
    if missing := required - chosen.files.keys():
        raise ValueError(f"Missing judgment Skill files: {sorted(missing)}")
    with TemporaryDirectory() as tmp:
        chosen.write(Path(tmp))
        check(Path(tmp), "--guideline")
    return chosen


def judge(folder: Path, rows: list[dict], skill: Skill, model: Model, timeout: int) -> list[dict]:
    papers = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    (folder / "papers.jsonl").write_text(papers, encoding="utf-8")
    run_agent(folder, skill, model, timeout, expect=["judged.jsonl"])
    result = folder / "judged.jsonl"
    if not result.is_symlink() and (not result.exists() or result.stat().st_size == 0):
        raise MissingOutput("Missing or empty judged.jsonl")
    if result.is_symlink() or not result.is_file():
        raise ValueError("Expected a regular judged.jsonl from agentrun")
    output = result.read_text(encoding="utf-8")
    with TemporaryDirectory() as tmp:
        clean = Path(tmp)
        skill.write(clean)
        (clean / "papers.jsonl").write_text(papers, encoding="utf-8")
        (clean / "judged.jsonl").write_text(output, encoding="utf-8")
        check(clean)
    return [json.loads(line) for line in output.splitlines() if line.strip()]


def check_input_format(saved: str, current: str) -> None:
    if saved != current:
        raise ValueError(f"Input format changed from {saved} to {current}. Start a new run.")


def collect(futures):
    wait(futures)
    return {r.id: r for future in futures for r in future.result()}
