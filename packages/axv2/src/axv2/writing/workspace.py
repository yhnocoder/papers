import json
import re
import shutil
import subprocess
from pathlib import Path
from tempfile import mkdtemp

import httpx
from prefect import get_run_logger
from prefect.runtime import task_run
from pydantic import BaseModel

from ..agent import MissingOutput
from ..config import cache_dir
from ..glossary import GlossaryIndex, ReadingTerms, Snapshot
from ..notes import IMAGE, Note, ReadingResult
from ..papers.figures import Figure, image_path, valid_image
from .models import ReadingPaper

FORMULA = re.compile(r"\$\$(.+?)\$\$|(?<!\\)\$([^$\n]+)\$", re.DOTALL)
KATEX = Path(__file__).with_name("katex.min.js")


def citations(paper: ReadingPaper) -> dict[str, str]:
    text = paper.text
    anchors = text.sections + text.exhibits
    return {f"https://arxiv.org/html/{paper.paper.name}#{key}": title for key, title in anchors}


def prepare(folder: Path, batch: list[ReadingPaper], snapshot: Snapshot, reviewer: str | None):
    index = GlossaryIndex(snapshot.terms)
    (folder / "glossary.json").write_text(snapshot.model_dump_json(), encoding="utf-8")
    lines = [f"试读模型 {reviewer or '关闭'}"]
    figures = {}
    for p in batch:
        dest = folder / "papers" / p.id
        (folder / "notes" / p.id).mkdir(parents=True)
        p.paper.fetch(p.source)
        text = p.text
        text.write(dest)
        lines.extend([f"## {p.paper.name}", p.title, p.abstract, f"来源 {p.source}"])
        if p.summary:
            lines.append(f"筛选线索（请核实）\n{p.summary}\n{p.why or ''}")
        lines.extend(f"[{title}]({url})" for url, title in citations(p).items())
        if p.kind == "featured" and text.references:
            (dest / "references.md").write_text(text.references + "\n", encoding="utf-8")
        terms = []
        for match in index.detect(p.title + "\n" + p.abstract + "\n" + text.body):
            term = match.term
            name = term.name if term.name == term.english else f"{term.name} · {term.english}"
            terms.append(f"## {term.id}\n{name}\n{term.definition}")
        (dest / "terms.md").write_text("\n\n".join(terms), encoding="utf-8")
        if p.kind != "skim":
            (dest / "figures.md").write_text(text.figure_index(), encoding="utf-8")
            figures.update({(p.id, f.id): f for f in text.figures})
    (folder / "papers.md").write_text("\n\n".join(lines), encoding="utf-8")
    return figures


def serve_figure(folder: Path, figures: dict[tuple[str, str], Figure]):
    request = folder / "request.json"
    if not request.is_file() or request.is_symlink():
        return
    paper, key = json.loads(request.read_text())
    request.unlink()
    dest = folder / "notes" / paper
    if dest.resolve() != dest:
        raise ValueError("Invalid note directory")
    figure = figures.get((paper, key))
    try:
        if figure is None:
            raise ValueError("Unknown figure")
        result = figure.prepare(render=True, output=dest)
        for row in result:
            row["path"] = str(Path(row["path"]).relative_to(folder))
    except (ValueError, FileNotFoundError, httpx.HTTPError) as exc:
        result = {"error": f"{paper} {key}: {exc}"}
    with (folder / "response.tmp").open("x") as file:
        json.dump(result, file)
    (folder / "response.tmp").replace(folder / "response.json")


def check_formulas(body: str, kind: str):
    formulas = FORMULA.findall(body)
    if not formulas:
        return
    if kind == "skim":
        raise ValueError("Skim 不使用公式")
    script = """const katex=require(process.argv[1])
for (const [block,inline] of JSON.parse(require('fs').readFileSync(0,'utf8')))
  katex.renderToString(block || inline, {displayMode:!!block, throwOnError:true})"""
    checked = subprocess.run(
        ["node", "-e", script, str(KATEX)], input=json.dumps(formulas), text=True, capture_output=True, check=False
    )
    if checked.returncode:
        raise ValueError(checked.stderr[-1200:])


def read(folder: Path, name: str) -> str:
    path = folder / name
    if path.resolve() != path:
        raise ValueError(f"Invalid output path: {path}")
    if not path.is_file() or not (data := path.read_text(encoding="utf-8")).strip():
        raise MissingOutput(f"Missing or empty file: {path}")
    return data


def result(folder: Path, p: ReadingPaper, snapshot: Snapshot, reviewer: str | None) -> ReadingResult:
    dest = folder / "notes" / p.id
    heading, _, body = read(dest, "note.md").partition("\n")
    if not heading.startswith("# ") or not body.strip():
        raise ValueError("Expected # title and Markdown body")
    terms = ReadingTerms.model_validate_json(read(dest, "terms.json"))
    note = Note(
        paper=p.paper,
        kind=p.kind,
        title=heading[2:],
        original_title=p.title,
        body=body.strip(),
        terms=terms.terms,
        summary=p.summary,
    )
    known = {t.id for t in snapshot.terms}
    for key, item in note.mentions(body).items():
        if not item.candidate and key not in known:
            raise ValueError(f"Unknown term {key}, supply candidate")
    check_formulas(body, p.kind)
    allowed = (
        {str(path.relative_to(p.paper.folder)): path for fig in p.text.figures for path in fig.paths}
        if p.kind != "skim"
        else {}
    )
    figures = {}
    if body.count("![") != len(IMAGE.findall(body)):
        raise ValueError("Invalid image or missing caption")
    for caption, src, _ in IMAGE.findall(body):
        diagram = p.kind == "featured" and re.fullmatch(r"figures/diagrams/[a-zA-Z0-9_-]+\.png", src)
        if not caption.strip() or not (src in allowed or diagram):
            raise ValueError(f"Invalid figure {src}")
        name = src.removeprefix("figures/")
        path = image_path(dest, name)
        if path.resolve() != path or not valid_image(path, data := path.read_bytes()):
            raise ValueError(f"Invalid image: {src}")
        if src in allowed and data != allowed[src].read_bytes():
            raise ValueError(f"Not an original image: {src}")
        figures[name] = data
    links = citations(p)
    for url in re.findall(r"\]\((https://arxiv.org/html/[^)]+)\)", body):
        if url not in links:
            raise ValueError(f"Unknown section: {url}")
    return ReadingResult(
        note,
        figures,
        draft=read(dest, "draft.md"),
        reader_report=read(dest, "reader-report.md") if reviewer else None,
        process=read(dest, "process.md") if p.kind == "interested" else None,
    )


class ReadingBatch(BaseModel):
    papers: list[ReadingPaper]
    snapshot: Snapshot
    reviewer: str | None

    def check(self, folder: Path) -> list[ReadingResult]:
        return [result(folder, p, self.snapshot, self.reviewer) for p in self.papers]

    def preserve(self, folder: Path) -> None:
        notes = folder / "notes"
        if notes.is_symlink() or not notes.is_dir() or not any(notes.glob("*/*")):
            return
        root = cache_dir() / "failures" / str(task_run.id)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        saved = Path(mkdtemp(dir=root, prefix="reading-"))
        (saved / "batch.json").write_text(self.model_dump_json(), encoding="utf-8")
        shutil.move(notes, saved / "notes")
        get_run_logger().warning("已保留整批稿件，修复后调用 axv2.revalidate_reading(%r)", str(saved))


def revalidate_reading(folder: Path | str) -> list[ReadingResult]:
    path = Path(folder).expanduser().resolve()
    batch = ReadingBatch.model_validate_json((path / "batch.json").read_bytes())
    return batch.check(path)
