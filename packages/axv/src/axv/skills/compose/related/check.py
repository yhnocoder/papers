import json
from functools import partial
from pathlib import Path
from typing import cast

from checking import Step, field_of, main, problems_against
from guide import GUIDES, Allowed, guide_path, guide_problems, stray_guides
from schema import JUDGMENT, REASONS

GLOSSARY = "glossary.json"
RELATED = "related"


def folder_problems(folder: Path, papers: list[object], _judged: list[object]) -> list[str]:
    asked = cast("list[object]", field_of(papers[0], "papers") or [])
    problems = stray_guides(folder, {RELATED})
    path = guide_path(folder, RELATED)
    if not path.is_file():
        return [*problems, f"还没有 {GUIDES}/{RELATED}.md"]
    terms = {term["id"] for term in json.loads((folder / GLOSSARY).read_text(encoding="utf-8"))["terms"]}
    allowed = Allowed({str(field_of(paper, "id")) for paper in asked}, "papers.md", terms, "不在术语表里；只能标术语表里有的术语")
    return problems + guide_problems(f"{GUIDES}/{RELATED}.md", path.read_text(encoding="utf-8"), allowed)


if __name__ == "__main__":
    main(Step(partial(problems_against, JUDGMENT, tagged=False), REASONS, own_text="id", papers_sharing_a_text=1, folder_problems=folder_problems))
