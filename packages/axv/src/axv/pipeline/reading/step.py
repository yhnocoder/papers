import json
import shutil
from collections import Counter
from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

from rich.console import RenderableType
from rich.text import Text

from axv.catalog.lookup import catalog_papers
from axv.common.errors import AxvError, UsageError
from axv.common.progress import status_line
from axv.papers.figures import FIGURES, Figure, Obtained, figures_in, obtained_figures
from axv.pipeline.curate import step as curate
from axv.pipeline.reading import STAGE
from axv.pipeline.recall import main_text
from axv.pipeline.recall.texts import APPENDIX_FILE, BODY_FILE, LIST, TEXTS, kept_texts, text_digests
from axv.pipeline.runtime.agents.chunks import CHUNKS, chunk_folders, write_named_chunks
from axv.pipeline.runtime.expectations import Outcome
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.results import FROM, INPUTS, carried_folders, rows_carried
from axv.pipeline.runtime.runs import RUN, Run, jsonl_text, read_json, read_jsonl, recorded, referenced, section
from axv.pipeline.runtime.status.tables import counts_table, papers_table
from axv.pipeline.runtime.step import DataFile, Given, Papers, Skill, Step, Taken, fields
from axv.pipeline.runtime.summary import JUDGMENTS
from axv.pipeline.tiers import FEATURED_TIER, INTERESTED, LABELS
from axv.pipeline.versions import VERSION
from axv.skills.checking import PAPERS
from axv.skills.reading.note import NOTE, length, parsed

NAME = STAGE
NOTED = (FEATURED_TIER, INTERESTED)
GLOSSARY = "glossary"
GLOSSARY_FILE = "glossary.json"
GLOSSARY_INDEX = "glossary.md"
NOTES = "notes"
NOTES_FILE = "notes.jsonl"
PROCESS = "process.md"
DRAFTS = "drafts"
KEPT_FROM_AGENT = (PROCESS, DRAFTS)
CARRIED = ("id", "title", VERSION, "tier", "chunk", "from_pdf")


class ReadingError(AxvError):
    pass


def noted(origin: Path) -> list[dict[str, Any]]:
    part = Run.of(origin).part(curate.NAME)
    if not (part.result / curate.TIERED).is_file():
        raise ReadingError(f"{part.result} holds no {curate.TIERED}; Reading goes on from a run of axv curate")
    reached = {paper["id"]: paper for paper in read_jsonl(part.result / PAPERS)}
    return [{name: (reached[row["id"]] | row)[name] for name in CARRIED} for row in read_jsonl(part.result / curate.TIERED)]


def take(given: Given) -> Taken:
    asked = given.asked
    if asked.day is None:
        if given.tier not in NOTED:
            raise UsageError("papers outside any day have no tier from Curate; give it with --as featured or --as interested")
        found = catalog_papers(asked.ids, given.config, given.environment)
        return Taken(
            [
                {"id": paper, "title": found[paper]["title"], VERSION: found[paper][VERSION], "tier": given.tier, "chunk": None, "from_pdf": None}
                for paper in asked.ids
            ]
        )
    if given.tier is not None:
        raise UsageError("--as gives the tier of papers outside any day; a paper of a day has the tier Curate gave it")
    origin = given.upstream(curate.STEP)
    taken_from = {curate.NAME: origin}
    tiered = noted(origin)
    if not asked.ids:
        return Taken([paper for paper in tiered if paper["tier"] in NOTED], taken_from=taken_from)
    by_id = {paper["id"]: paper for paper in tiered}
    named = Run.of(origin).full_name
    if unknown := [paper for paper in asked.ids if paper not in by_id]:
        raise ReadingError(f"Curate of {asked.day.isoformat()} ({named}) gave no tier to {', '.join(unknown)}")
    if unnoted := [f"{paper} ({LABELS[by_id[paper]['tier']]})" for paper in asked.ids if by_id[paper]["tier"] not in NOTED]:
        raise ReadingError(
            f"Reading writes notes for Featured and Interested papers only,"
            f" and Curate of {asked.day.isoformat()} ({named}) put these lower: {', '.join(unnoted)}"
        )
    return Taken([by_id[paper] for paper in asked.ids], taken_from=taken_from)


def main_text_run(origin: Path) -> Run | None:
    inputs = origin / curate.NAME / INPUTS
    if inputs.is_file():
        held = next((section(row, FROM).get(main_text.NAME) for row in read_jsonl(inputs) if section(row, FROM).get(main_text.NAME)), None)
        return None if held is None else Run.of(referenced(held["run"], Run.of(origin).folder)).part(main_text.NAME)
    went_on_from = read_json(origin / RUN).get("from")
    return Run.of(referenced(went_on_from, Run.of(origin).folder)).part(main_text.NAME) if went_on_from else None


def paper_figures(texts: Path) -> list[Figure]:
    found = figures_in((texts / BODY_FILE).read_text(encoding="utf-8"), BODY_FILE)
    appendix = texts / APPENDIX_FILE
    return found + (figures_in(appendix.read_text(encoding="utf-8"), APPENDIX_FILE) if appendix.is_file() else [])


def figure_lines(paper: str, figures: Sequence[Obtained]) -> list[str]:
    if not figures:
        return ["- 图：没有能用的图"]
    lines = [f"- 图：{len(figures)} 张，按在原文里出现的顺序；每张图的图注在原文里图片那一行的后面"]
    for each in figures:
        figure = each.figure
        lines.append(f"  - `{TEXTS}/{paper}/{FIGURES}/{figure.file}`：{figure.text} 第 {figure.line} 行；引用地址 `{figure.url}`")
    return lines


def file_lines(paper: Mapping[str, Any], texts: Path) -> list[str]:
    folder = f"{TEXTS}/{paper['id']}"
    body = f"- 正文：`{folder}/{BODY_FILE}`，{len((texts / BODY_FILE).read_text(encoding='utf-8')):,} 字符"
    appendix = texts / APPENDIX_FILE
    if paper["from_pdf"]:
        return [body + "。这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾", "- 附录：没有单独的文件，见上一条"]
    if appendix.is_file():
        return [body, f"- 附录：`{folder}/{APPENDIX_FILE}`，{len(appendix.read_text(encoding='utf-8')):,} 字符"]
    return [body, "- 附录：没有"]


def listing(paper: Mapping[str, Any], texts: Path, figures: Sequence[Obtained]) -> str:
    files = file_lines(paper, texts)
    lines = ["# 这一篇论文", "", f"## {paper['id']}", "", paper["title"], "", f"- 档位：{LABELS[paper['tier']]}", *files, *figure_lines(paper["id"], figures)]
    return "\n".join(lines) + "\n"


def glossary_index(glossary: Path) -> str:
    terms = json.loads(glossary.read_text(encoding="utf-8"))["terms"]
    lines = "".join(f"- {term['id']}：{term['term']}（{term['en']}）\n" for term in terms)
    return "# 术语表\n\n" + (lines or "术语表还是空的，正文里标出的术语都是新术语。\n")


def prepare(part: Run, papers: Papers, chosen: Mapping[str, Any], given: Given) -> None:
    texts = part.work / TEXTS
    origin = given.taken_from.get(curate.NAME)
    from_pdf = kept_texts(texts, papers, given.config, given.environment, None if origin is None else main_text_run(origin))
    papers = [paper | {"from_pdf": from_pdf[paper["id"]]} if paper["id"] in from_pdf else paper for paper in papers]
    folders = {paper["id"]: texts / paper["id"] for paper in papers}
    asked = {paper["id"]: [] if paper["from_pdf"] else paper_figures(folders[paper["id"]]) for paper in papers}
    with status_line(given.environment.stderr, f"Obtaining the figures of {counted(len(papers), 'paper')}"):
        obtained, missed = obtained_figures([figure for figures in asked.values() for figure in figures], given.config, given.environment)
    if missed:
        reasons = ", ".join(f"{url} ({why})" for url, why in missed.items())
        given.environment.stderr.write(f"Left out {counted(len(missed), 'figure')} that could not be obtained: {reasons}\n")
    by_paper = {paper: [each for each in obtained if each.figure in figures] for paper, figures in asked.items()}
    glossary = Path(chosen[GLOSSARY])
    index = glossary_index(glossary)

    def write(folder: Path, group: Sequence[Mapping[str, Any]]) -> None:
        paper = group[0]
        texts = folder / TEXTS / paper["id"]
        shutil.copytree(folders[paper["id"]], texts)
        for each in by_paper[paper["id"]]:
            (texts / FIGURES / each.figure.file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(each.path, texts / FIGURES / each.figure.file)
        offered = [{"url": each.figure.url, "file": f"{TEXTS}/{paper['id']}/{FIGURES}/{each.figure.file}"} for each in by_paper[paper["id"]]]
        (folder / PAPERS).write_text(jsonl_text([{"id": paper["id"], "title": paper["title"], "tier": paper["tier"], "figures": offered}]), encoding="utf-8")
        (folder / LIST).write_text(listing(paper, texts, by_paper[paper["id"]]), encoding="utf-8")
        shutil.copyfile(glossary, folder / GLOSSARY_FILE)
        (folder / GLOSSARY_INDEX).write_text(index, encoding="utf-8")

    write_named_chunks(part, papers, {paper["id"]: (paper["tier"], [paper]) for paper in papers}, write)


def digests(part: Run) -> dict[str, dict[str, str]]:
    glossaries = {chunk.name: sha256((chunk / GLOSSARY_FILE).read_bytes()).hexdigest() for chunk in chunk_folders(part) if (chunk / GLOSSARY_FILE).is_file()}
    found = text_digests(part)
    return {paper: held | ({"glossary_sha256": glossaries[paper]} if paper in glossaries else {}) for paper, held in found.items()}


def kept_note(part: Run, row: Mapping[str, Any], tiers: Mapping[str, str]) -> dict[str, Any]:
    chunk = part.work / CHUNKS / row["chunk"]
    kept = part.result / NOTES / row["id"]
    shutil.rmtree(kept, ignore_errors=True)
    kept.mkdir(parents=True)
    shutil.copyfile(chunk / NOTE, kept / NOTE)
    for name in KEPT_FROM_AGENT:
        if (chunk / name).is_dir():
            shutil.copytree(chunk / name, kept / name)
        elif (chunk / name).is_file():
            shutil.copyfile(chunk / name, kept / name)
    note = parsed((kept / NOTE).read_text(encoding="utf-8"))
    for image in note.images:
        if image.drawn:
            (kept / image.src).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(chunk / image.src, kept / image.src)
    figures = [{"src": image.src, "caption": image.caption, "drawn": image.drawn} for image in note.images]
    return {
        "id": row["id"],
        "tier": tiers[row["id"]],
        "title": note.title,
        "figures": figures,
        "formulas": len(note.formulas),
        "glossary": list(dict.fromkeys(note.marks)),
        "terms": row["terms"],
        "length": length(note),
    }


def statistics(notes: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    tiers = Counter(note["tier"] for note in notes)
    return {
        "counts": {
            "judged": len(notes),
            "by_tier": {tier: tiers[tier] for tier in NOTED},
            "figures": sum(len(note["figures"]) for note in notes),
            "drawn": sum(figure["drawn"] for note in notes for figure in note["figures"]),
            "formulas": sum(note["formulas"] for note in notes),
            "new_terms": sum(len(note["terms"]) for note in notes),
        },
        "notes": [{**{name: note[name] for name in ("id", "tier", "title", "length", "formulas")}, "figures": len(note["figures"])} for note in notes],
    }


def sum_up(part: Run, judgments: Sequence[Mapping[str, Any]], papers: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    tiers = {paper["id"]: paper["tier"] for paper in papers}
    notes = [kept_note(part, row, tiers) for row in judgments]
    (part.result / NOTES_FILE).write_text(jsonl_text(notes), encoding="utf-8")
    return {"notes": recorded(part.result / NOTES_FILE, part.folder), "statistics": statistics(notes)}


def carry(part: Run, base: Run, redone: Sequence[str]) -> None:
    rows_carried(PAPERS, JUDGMENTS, NOTES_FILE)(part, base, redone)
    carried_folders(part.result / NOTES, base.result / NOTES, lambda name: name not in redone)


def outcomes(part: Run, _last: bool) -> dict[str, Outcome]:  # noqa: FBT001
    path = part.result / NOTES_FILE
    rows = read_jsonl(path) if path.is_file() else []
    return {row["id"]: Outcome(NAME, row["tier"], {"judged": row["tier"], "why": row["title"], "note": None}) for row in rows}


def shown(statistics: Mapping[str, Any], _folder: Path) -> list[RenderableType]:
    counts = statistics["counts"]
    parts: list[RenderableType] = [
        counts_table("Notes", {LABELS[tier]: counts["by_tier"][tier] for tier in NOTED}),
        Text(
            f"{counted(counts['figures'], 'figure')}, {counts['drawn']} drawn; {counted(counts['formulas'], 'formula')};"
            f" {counted(counts['new_terms'], 'new term')}"
        ),
    ]
    if statistics["notes"]:
        rows = [
            {"id": note["id"], "title": note["title"], "note": f"{LABELS[note['tier']]}, length {note['length']}, {counted(note['figures'], 'figure')}"}
            for note in statistics["notes"]
        ]
        parts.append(papers_table("Notes written", rows, "note"))
    return parts


def ended(counts: Mapping[str, Any], _papers: int) -> str | None:
    tiers: Mapping[str, int] = counts.get("by_tier") or {}
    return ", ".join(f"{count} {LABELS[tier]}" for tier, count in tiers.items()) + " notes" if tiers else None


STEP = Step(
    name=NAME,
    title="Reading",
    stage=STAGE,
    skills=(
        Skill(FEATURED_TIER, f"{FEATURED_TIER}_instructions", "how the note of a Featured paper is written", model="opus"),
        Skill(INTERESTED, f"{INTERESTED}_instructions", "how the note of an Interested paper is written", model="sonnet"),
    ),
    sizes=(),
    timeout=3600,
    model=None,
    source=curate.STEP,
    expected=(),
    preparing="Copying the main texts, obtaining the figures and writing the chunks",
    counts=frozenset(statistics([])["counts"]),
    take=take,
    entering=None,
    inputs=fields("id", VERSION, "tier"),
    digests=digests,
    prepare=prepare,
    sum_up=sum_up,
    outcomes=outcomes,
    shown=shown,
    ended=ended,
    files=(DataFile(GLOSSARY, "the glossary, a JSON file whose terms the notes mark and look up", cached=GLOSSARY_FILE),),
    subagents=True,
    results=(PAPERS, JUDGMENTS, NOTES_FILE, f"{NOTES}/*/{NOTE}", f"{NOTES}/*/{FIGURES}/**/*"),
    process=(f"{NOTES}/*/{PROCESS}", f"{NOTES}/*/{DRAFTS}/**/*"),
    cleared={NOTES_FILE: ("note",)},
    carry=carry,
)
