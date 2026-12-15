from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

from axv.environment import Environment
from axv.errors import AxvError
from axv.papers.batch import obtain_each
from axv.papers.commands import arxiv_library, conversion_module
from axv.papers.library import Obtained
from axv.papers.rendering import APPENDIX, BODY, Rendering
from axv.papers.sources import SOURCES
from axv.papers.target import Paper
from axv.progress import Say
from axv.recall.abstract import enters_main_text
from axv.recall.stage import PAPERS, Run, jsonl_text, read_jsonl, stage
from axv.recall.tiers import INTERESTED, MAIN_TEXT_TIERS, NOTED, OUT, RELATED

TEXTS = "papers"
LIST = "papers.md"
BODY_FILE = "paper.md"
APPENDIX_FILE = "appendix.md"
CANDIDATE = "featured_candidate"
CONTRIBUTION_REASONS = ("weak_contribution", "vague_claims")
CHUNK_FIELDS = ("id", "title", "question")
LINE_CHARS = 1000


@dataclass(frozen=True, slots=True)
class Text:
    paper: Mapping[str, Any]
    body: str
    appendix: str
    from_pdf: bool


def entering(abstract: Path, judgments: str) -> list[dict[str, Any]]:
    titles = {paper["id"]: paper["title"] for paper in read_jsonl(abstract / PAPERS)}
    rows = read_jsonl(abstract / judgments)
    return [{"id": row["id"], "title": titles[row["id"]], "question": row["question"]} for row in rows if enters_main_text(row)]


def obtain_texts(papers: Sequence[Mapping[str, Any]], config: Path | None, environment: Environment, say: Say) -> tuple[list[Text], dict[str, str]]:
    render = cast("Callable[[str, bytes, str], Rendering]", conversion_module().rendered)
    library = arxiv_library(None, config, SOURCES, environment)
    texts: dict[str, Text] = {}
    missing: dict[str, str] = {}
    done = 0

    def obtain(paper: Mapping[str, Any]) -> Obtained:
        say(f"Obtaining the main text of {paper['id']}, after {done} of {len(papers)}")
        return library.obtain(Paper(paper["id"]), refresh=False)

    def obtained(paper: Mapping[str, Any], got: Obtained) -> None:
        nonlocal done
        whence = "kept in the cache" if got.cached else "just downloaded"
        say(f"Converting the {got.source.page} of {paper['id']} into Markdown, {whence}, after {done} of {len(papers)}")
        done += 1
        try:
            rendering = render(got.source.page, got.copy.path.read_bytes(), got.source.canonical(got.copy.paper))
        except AxvError as error:
            missing[paper["id"]] = str(error)
            return
        parts = rendering.parts
        texts[paper["id"]] = Text(paper, parts[BODY], parts.get(APPENDIX, "").strip(), from_pdf=APPENDIX not in parts)

    def missed(paper: Mapping[str, Any], error: AxvError) -> None:
        nonlocal done
        done += 1
        missing[paper["id"]] = str(error)

    obtain_each(papers, obtain, obtained, missed)
    return [texts[paper["id"]] for paper in papers if paper["id"] in texts], missing


def grouped(texts: Sequence[Text], size: int, chars: int) -> list[list[Text]]:
    groups: list[list[Text]] = []
    current: list[Text] = []
    total = 0
    for text in texts:
        if current and (len(current) == size or total + len(text.body) > chars):
            groups.append(current)
            current, total = [], 0
        current.append(text)
        total += len(text.body)
    return [*groups, current] if current else groups


def file_lines(paper: str, body: int, appendix: int, *, from_pdf: bool) -> list[str]:
    folder = f"{TEXTS}/{paper}"
    text = f"- 正文：`{folder}/{BODY_FILE}`，{body:,} 字符"
    if from_pdf:
        return [text + "。这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾，判断时可以跳过", "- 附录：没有单独的文件，见上一条"]
    if appendix:
        return [text, f"- 附录：`{folder}/{APPENDIX_FILE}`，{appendix:,} 字符，读完正文仍判断不出时才读"]
    return [text, "- 附录：没有"]


def listing(texts: Sequence[Text]) -> str:
    lines = ["# 这一份的论文", "", f"共 {len(texts)} 篇，按顺序判断。"]
    for number, text in enumerate(texts, 1):
        paper = text.paper
        files = file_lines(paper["id"], len(text.body), len(text.appendix), from_pdf=text.from_pdf)
        question = f"- 摘要筛选留下的问题：{paper['question']}" if paper["question"] else "- 摘要筛选留下的问题：没有"
        lines += ["", f"## {number}. {paper['id']}", "", paper["title"], "", *files, question]
    return "\n".join(lines) + "\n"


def broken_line(line: str) -> list[str]:
    pieces: list[str] = []
    while len(line) > LINE_CHARS:
        cut = line.rfind(" ", 1, LINE_CHARS + 1)
        if cut == -1:
            pieces.append(line[:LINE_CHARS])
            line = line[LINE_CHARS:]
        else:
            pieces.append(line[:cut])
            line = line[cut + 1 :]
    return [*pieces, line]


def readable_lines(text: str) -> str:
    return "\n".join(piece for line in text.split("\n") for piece in broken_line(line))


def write_chunk(folder: Path, texts: Sequence[Text]) -> None:
    (folder / PAPERS).write_text(jsonl_text({name: text.paper[name] for name in CHUNK_FIELDS} for text in texts), encoding="utf-8")
    (folder / LIST).write_text(listing(texts), encoding="utf-8")
    for text in texts:
        paper_folder = folder / TEXTS / text.paper["id"]
        paper_folder.mkdir(parents=True)
        (paper_folder / BODY_FILE).write_text(readable_lines(text.body), encoding="utf-8")
        if text.appendix and not text.from_pdf:
            (paper_folder / APPENDIX_FILE).write_text(readable_lines(text.appendix) + "\n", encoding="utf-8")


def stage_main_text(part: Run, texts: Sequence[Text], missing: Mapping[str, str], papers: Sequence[Mapping[str, Any]], sizes: Mapping[str, int]) -> None:
    by_id = {text.paper["id"]: text for text in texts}
    rows = [
        {
            **{name: paper[name] for name in CHUNK_FIELDS},
            "chars": {"body": len(by_id[paper["id"]].body), "appendix": len(by_id[paper["id"]].appendix)} if paper["id"] in by_id else None,
            "from_pdf": by_id[paper["id"]].from_pdf if paper["id"] in by_id else None,
            "missing": missing.get(paper["id"]),
        }
        for paper in papers
    ]
    stage(part, rows, grouped(texts, sizes["chunk_size"], sizes["chunk_chars"]), write_chunk)


def candidate(row: Mapping[str, Any]) -> bool:
    return bool(row.get(CANDIDATE))


def enters_featured(row: Mapping[str, Any]) -> bool:
    return candidate(row) or row["tier"] == INTERESTED


def cannot_judge(row: Mapping[str, Any]) -> bool:
    return row["tier"] == NOTED and row["reason"] not in CONTRIBUTION_REASONS


def listed(judgments: Sequence[Mapping[str, Any]], titles: Mapping[str, str], fields: Sequence[str]) -> list[dict[str, Any]]:
    return [{"id": row["id"], "title": titles.get(row["id"], ""), **{name: row[name] for name in fields}} for row in judgments]


def statistics(judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    titles = {paper["id"]: paper["title"] for paper in papers}
    counts = Counter(row["tier"] for row in judgments)
    enough = [row for row in judgments if row["tier"] in (INTERESTED, RELATED)]
    noted = [row for row in judgments if row["tier"] == NOTED and not cannot_judge(row)]

    def by_reason(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
        return dict(Counter(row["reason"] for row in rows).most_common())

    enough_fields = ("directions", "reason", CANDIDATE, "summary")
    return {
        "papers": len(judgments),
        "counts": {tier: counts[tier] for tier in MAIN_TEXT_TIERS},
        "featured_candidates": sum(map(candidate, judgments)),
        "enters_featured": sum(map(enters_featured, judgments)),
        "related_or_above_by_direction": dict(Counter(direction for row in enough for direction in row["directions"]).most_common()),
        "noted_by_reason": by_reason([row for row in judgments if row["tier"] == NOTED]),
        "out_by_reason": by_reason([row for row in judgments if row["tier"] == OUT]),
        "technical_reports": sum(row["reason"] == "technical_report" for row in judgments),
        "interested_papers": listed([row for row in enough if row["tier"] == INTERESTED], titles, enough_fields),
        "related_papers": listed([row for row in enough if row["tier"] == RELATED], titles, enough_fields),
        "noted_papers": listed(noted, titles, ("directions", "reason", "why", "summary")),
        "cannot_judge": listed([row for row in judgments if cannot_judge(row)], titles, ("reason", "why", "summary")),
        "without_text": [{"id": paper["id"], "title": paper["title"], "missing": paper["missing"]} for paper in papers if paper["missing"]],
    }


def verdict(row: Mapping[str, Any]) -> dict[str, Any]:
    marks = [row["tier"], *(["featured candidate"] if candidate(row) else []), *filter(None, [row["reason"]]), *row["directions"]]
    return {"judged": " · ".join(marks), "why": row["why"], "note": row["answer"]}
