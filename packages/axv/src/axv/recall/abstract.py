from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from axv.recall.batch import FIELDS
from axv.recall.stage import PAPERS, Run, jsonl_text, stage

PAGES = "pages"
ENTERS_MAIN_TEXT = ("want", "unsure", "cannot_judge")
INTERESTS = ("want", "unsure", "cannot_judge", "no")
LABELS = {"want": "want", "unsure": "unsure", "cannot_judge": "cannot judge", "no": "no"}


def paper_text(paper: Mapping[str, Any]) -> str:
    details = [
        f"作者：{paper['authors']}" if paper.get("authors") else None,
        f"分类：{', '.join(paper['cats'])}" if paper.get("cats") else None,
        f"comment：{paper['comments']}" if paper.get("comments") else None,
    ]
    return "\n\n".join([f"## {paper['id']}", f"**{paper['title']}**", *filter(None, details), paper["abstract"]])


def write_pages(folder: Path, papers: Sequence[Mapping[str, Any]], size: int) -> None:
    folder.mkdir()
    for number, start in enumerate(range(0, len(papers), size), 1):
        (folder / f"{number:02d}.md").write_text("\n\n".join(paper_text(paper) for paper in papers[start : start + size]) + "\n", encoding="utf-8")


def stage_abstract(part: Run, papers: Sequence[Mapping[str, Any]], sizes: Mapping[str, int]) -> None:
    rows = [{name: paper.get(name) for name in FIELDS} for paper in papers]
    groups = [rows[start : start + sizes["chunk_size"]] for start in range(0, len(rows), sizes["chunk_size"])]

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        (folder / PAPERS).write_text(jsonl_text(group), encoding="utf-8")
        write_pages(folder / PAGES, group, sizes["page_size"])

    stage(part, rows, groups, write)


def enters_main_text(row: Mapping[str, Any]) -> bool:
    return row["interest"] in ENTERS_MAIN_TEXT


def statistics(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str]) -> dict[str, Any]:
    interests = Counter(row["interest"] for row in judgments)
    entering = sum(interests[interest] for interest in ENTERS_MAIN_TEXT)

    def by_reason(interest: str) -> dict[str, int]:
        return dict(Counter(row["reason"] for row in judgments if row["interest"] == interest).most_common())

    return {
        "counts": {
            "judged": len(judgments),
            "by_interest": {interest: interests[interest] for interest in INTERESTS},
            "enters_main_text": entering,
            "enters_main_text_rate": round(entering / len(judgments), 3) if judgments else None,
            "want_by_direction": dict(Counter(direction for row in judgments if row["interest"] == "want" for direction in row["directions"]).most_common()),
            "unsure_by_reason": by_reason("unsure"),
            "no_by_reason": by_reason("no"),
        },
        "cannot_judge": [
            {"id": row["id"], "title": titles.get(row["id"], ""), "reason": row["reason"], "why": row["why"]}
            for row in judgments
            if row["interest"] == "cannot_judge"
        ],
    }


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    judged = " · ".join([LABELS[row["interest"]], *filter(None, [row["reason"]]), *row["directions"]])
    return {"judged": judged, "why": row["why"], "note": row["question"]}
