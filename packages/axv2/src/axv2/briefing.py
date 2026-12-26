from collections.abc import Iterable
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from prefect import flow, task
from prefect.cache_policies import INPUTS
from pydantic import PositiveInt

from .agent import Skill, agent_sessions, run_agent
from .glossary.models import MARK
from .judgments import SKILLS
from .notes import LINK, Briefing, BriefingSection, Note, ReadingResult
from .papers import paper_names

__all__ = ["LINK", "Briefing", "BriefingSection", "check", "prepare", "write_briefing"]


def note_text(note: Note) -> str:
    names = {k: v.candidate.name for k, v in note.terms.items() if v.candidate}
    for key, label in MARK.findall(note.body):
        if label:
            names.setdefault(key, label)
    body = MARK.sub(lambda m: m[2] or names.get(m[1], m[0]), note.body.strip())
    context = [f"- {names.get(k, f'[[{k}]]')} · {v.context}" for k, v in sorted(note.terms.items()) if v.context]
    return body + ("\n\n## 本文中的术语\n\n" + "\n".join(context) if context else "")


def prepare(notes: Iterable[Note | ReadingResult]) -> dict[str, dict[str, str]]:
    finished = [n.note if isinstance(n, ReadingResult) else n for n in notes]
    paper_names([n.paper for n in finished])
    sections = {}
    for n in sorted(finished, key=lambda n: n.paper.id):
        if not n.body.strip():
            raise ValueError(f"Empty note for {n.paper.name}")
        files = sections.setdefault(n.kind, {"notes.md": f"# {n.kind.title()}\n\n"})
        path = f"notes/{n.paper.name}.md"
        files["notes.md"] += f"- {path} · {n.title} · {n.original_title}\n"
        files[path] = note_text(n)
    return sections


def check(folder: Path, files: set[str]) -> BriefingSection:
    output = folder / "briefing.md"
    if output.is_symlink() or not output.is_file():
        raise ValueError("Expected a regular briefing.md")
    body = output.read_text(encoding="utf-8").strip()
    section = BriefingSection(body=body)
    for paper in section.papers:
        if f"notes/{paper.name}.md" not in files:
            raise ValueError(f"Not in this section: {paper.name}")
    return section


@task(task_run_name="briefing-{kind}", persist_result=True, retries=0, cache_policy=INPUTS - "timeout")
def draft(
    kind: str, files: dict[str, str], skill: Skill, model: str, timeout: int, experiment: UUID | None
) -> BriefingSection:
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        (folder / "notes").mkdir()
        for name, text in files.items():
            (folder / name).write_text(text, encoding="utf-8")
        run_agent(folder, skill, model, timeout)
        return check(folder, set(files))


@flow(persist_result=True, retries=0)
def briefing_flow(
    sections: dict[str, dict[str, str]], skill: Skill, model: str, timeout: PositiveInt, experiment: UUID | None
) -> Briefing:
    if not sections:
        return Briefing()

    def write(kind: str) -> BriefingSection | None:
        if kind in sections:
            return draft(kind, sections[kind], skill, model, timeout, experiment)
        return None

    with agent_sessions(model):
        return Briefing(interested=write("interested"), skim=write("skim"))


def write_briefing(
    notes: Iterable[Note | ReadingResult],
    *,
    skill: Skill | None = None,
    model: str = "opus",
    timeout: int = 900,
    force: bool = False,
) -> Briefing:
    chosen = Skill.load(SKILLS / "briefing") if skill is None else Skill(files=skill.files)
    return briefing_flow(prepare(notes), chosen, model, timeout, uuid4() if force else None)
