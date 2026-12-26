import os
from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from prefect import flow, task
from prefect.cache_policies import INPUTS
from pydantic import PositiveInt

from ..agent import Skill, agent_sessions, run_agent
from ..judgments import SKILLS
from ..notes import ReadingResult
from .models import Note, Snapshot
from .review import GlossaryResult, Review, check, prepare
from .store import snapshot as current_snapshot


@task(persist_result=True, cache_policy=INPUTS - "timeout", retries=0)
def review_terms(files: dict[str, str], skill: Skill, model: str, timeout: int, experiment: UUID | None) -> Review:
    if os.getenv("AXV2_OFFLINE") == "1":
        raise RuntimeError("No saved Glossary review for these inputs in offline mode")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        for name, data in files.items():
            (folder / name).write_text(data, encoding="utf-8")
        run_agent(folder, skill, model, timeout)
        return check(folder, files)


@flow(persist_result=True, retries=0)
def collect_flow(
    notes: list[Note], snapshot: Snapshot, skill: Skill, model: str, timeout: PositiveInt, experiment: UUID | None
) -> GlossaryResult:
    files = prepare(notes, snapshot)
    if not files:
        return Review().resolve(notes, snapshot)
    with agent_sessions(model):
        review = review_terms(files, skill, model, timeout, experiment)
        return review.resolve(notes, snapshot)


def collect(
    notes: Iterable[Note | ReadingResult],
    *,
    snapshot: Snapshot | None = None,
    skill: Skill | None = None,
    model: str = "sonnet",
    timeout: int = 1800,
    force: bool = False,
) -> GlossaryResult:
    chosen = Skill.load(SKILLS / "glossary") if skill is None else Skill(files=skill.files)
    if missing := {"SKILL.md", "check.py"} - chosen.files.keys():
        raise ValueError(f"Missing Glossary Skill files: {sorted(missing)}")
    entries = (item.note if isinstance(item, ReadingResult) else item for item in notes)
    return collect_flow(
        sorted(entries, key=lambda n: n.paper.name),
        current_snapshot() if snapshot is None else snapshot,
        chosen,
        model,
        timeout,
        uuid4() if force else None,
    )
