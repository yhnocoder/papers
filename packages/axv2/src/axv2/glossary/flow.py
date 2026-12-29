import os
from collections.abc import Iterable
from pathlib import Path

from prefect import flow, task
from prefect.cache_policies import INPUTS
from pydantic import PositiveInt

from ..agent import FALLBACKS, MissingOutput, Model, Skill, agent_sessions, model_tag, run_agent, run_with_fallback
from ..judgments import SKILLS
from ..notes import ReadingResult
from ..usage import measured
from .models import Note, Snapshot
from .review import GlossaryResult, Review, check, prepare
from .store import snapshot as current_snapshot


@task(persist_result=True, cache_policy=INPUTS - "timeout" - "fallback", retries=0)
def review_terms(
    files: dict[str, str],
    skill: Skill,
    model: str | Model,
    timeout: int,
    experiment: str | None,
    fallback: bool = True,
) -> Review:
    if os.getenv("AXV2_OFFLINE") == "1":
        raise RuntimeError("No saved Glossary review for these inputs in offline mode")

    def attempt(folder: Path, selected: Model):
        for name, data in files.items():
            (folder / name).write_text(data, encoding="utf-8")
        run_agent(folder, skill, selected, timeout, expect=[f"{key}.json" for key in Review.model_fields])
        for key in Review.model_fields:
            output = folder / f"{key}.json"
            if not output.is_symlink() and (not output.exists() or output.stat().st_size == 0):
                raise MissingOutput(f"Missing or empty {output.name}")
        return check(folder, files)

    return run_with_fallback(model, FALLBACKS if fallback else (), attempt)


@flow(persist_result=True, retries=0)
@measured
def glossary_flow(
    notes: list[Note],
    snapshot: Snapshot,
    skill: Skill,
    model: str | Model,
    timeout: PositiveInt,
    experiment: str | None,
    fallback: bool = True,
    force: bool = False,
) -> GlossaryResult:
    files = prepare(notes, snapshot)
    if not files:
        return Review().resolve(notes, snapshot)
    with agent_sessions(model):
        review = review_terms.with_options(tags=[model_tag(model)], refresh_cache=force)(
            files, skill, model, timeout, experiment, fallback
        )
        return review.resolve(notes, snapshot)


def collect(
    notes: Iterable[Note | ReadingResult],
    *,
    snapshot: Snapshot | None = None,
    skill: Skill | None = None,
    model: str | Model = "sonnet",
    timeout: int = 1800,
    force: bool = False,
    experiment: str | None = None,
    fallback: bool = True,
) -> GlossaryResult:
    chosen = Skill.load(SKILLS / "glossary") if skill is None else Skill(files=skill.files)
    if missing := {"SKILL.md", "check.py"} - chosen.files.keys():
        raise ValueError(f"Missing Glossary Skill files: {sorted(missing)}")
    entries = (item.note if isinstance(item, ReadingResult) else item for item in notes)
    return glossary_flow(
        sorted(entries, key=lambda n: n.paper.name),
        current_snapshot() if snapshot is None else snapshot,
        chosen,
        model,
        timeout,
        experiment,
        fallback,
        force=force,
    )
