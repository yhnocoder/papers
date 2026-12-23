import hashlib
import json
import os
import re
import shutil
import struct
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path, PurePosixPath
from typing import Any, cast

import pymupdf

from axv.common.errors import AxvError
from axv.common.files import replace_with
from axv.papers.figures import FIGURES
from axv.pipeline.compose.assembly import EDITION_FILE, Caches, Composed
from axv.pipeline.compose.day import Day, Noted
from axv.pipeline.compose.terms import handle
from axv.pipeline.compose.tex import unicode_of
from axv.pipeline.tiers import FEATURED_TIER, INTERESTED, RELATED, SKIM
from axv.skills.reading.katex import failure
from axv.skills.reading.note import FORMULA, IMAGE, MARK, parsed
from axv.skills.reading.render import DPI_FOR_POINT_SIZES, WIDEST, ZOOM, png_of

SCHEMA = 1
DRAWN = "drawn"
PNG = ".png"
RENDERINGS_KEPT_UNUSED = timedelta(days=30)
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
ARXIV_FIGURE = re.compile(r"https://arxiv\.org/html/(?P<name>[^/\s]+)/(?P<file>[^\s)]+)")
MENTION = re.compile(r"\[\[@(?P<id>[^\]|]*)(?:\|(?P<shown>[^\]]*))?\]\]")
WITH_ABSTRACT = (FEATURED_TIER, INTERESTED, SKIM, RELATED)


class EditionError(AxvError):
    pass


@dataclass(slots=True)
class Pictures:
    folder: Path
    caches: Caches
    used_at: datetime
    problems: list[str] = field(default_factory=list[str])

    def source_of(self, noted: Noted, src: str) -> tuple[Path, str, bool] | None:
        if src.startswith(FIGURES + "/"):
            return noted.folder / src, f"{noted.paper}-{DRAWN}-{PurePosixPath(src).stem}{PNG}", True
        found = ARXIV_FIGURE.fullmatch(src)
        if found is None:
            self.problems.append(f"the note of {noted.paper} ({noted.tier}) has a figure that is neither drawn nor from arXiv HTML: {src}")
            return None
        return self.caches.papers / found["name"] / FIGURES / found["file"], f"{noted.paper}-{PurePosixPath(found['file']).stem}{PNG}", False

    def kept(self, noted: Noted, src: str) -> tuple[str, dict[str, Any]] | None:
        found = self.source_of(noted, src)
        if found is None:
            return None
        source, name, drawn = found
        if not source.is_file():
            self.problems.append(f"the figure {src} of the note of {noted.paper} ({noted.tier}) is not at {source}")
            return None
        picture = self.png_bytes(source)
        target = self.folder / name
        if target.is_file() and target.read_bytes() != picture:
            self.problems.append(f"two figures of {noted.paper} are both kept as {name}")
            return None
        target.write_bytes(picture)
        width, height = png_size(picture)
        return name, {"sha256": hashlib.sha256(picture).hexdigest(), "width": width, "height": height, "drawn": drawn}

    def png_bytes(self, source: Path) -> bytes:
        content = source.read_bytes()
        if source.suffix.lower() == ".svg":
            rendering = self.caches.renderings / rendering_name(content)
            if not rendering.is_file():
                replace_with(rendering, png_of(source))
            os.utime(rendering, (self.used_at.timestamp(), self.used_at.timestamp()))
            return rendering.read_bytes()
        if content.startswith(PNG_SIGNATURE):
            return content
        return cast("bytes", pymupdf.Pixmap(content).tobytes("png"))  # pyright: ignore[reportUnknownMemberType]


def forget_unused(renderings: Path, now: datetime) -> None:
    oldest_kept = (now - RENDERINGS_KEPT_UNUSED).timestamp()
    for rendering in renderings.glob(f"*{PNG}"):
        if rendering.stat().st_mtime < oldest_kept:
            rendering.unlink(missing_ok=True)


def rendering_name(svg: bytes) -> str:
    drawn_as = f"{DPI_FOR_POINT_SIZES} {ZOOM} {WIDEST}".encode()
    return hashlib.sha256(drawn_as + b"\n" + svg).hexdigest() + PNG


def png_size(picture: bytes) -> tuple[int, int]:
    width, height = struct.unpack(">II", picture[16:24])
    return width, height


def renamed_terms(body: str, paper: str, term_ids: Mapping[str, str]) -> str:
    def renamed(match: re.Match[str]) -> str:
        term = match["id"].strip()
        final = term_ids.get(handle(paper, term), term)
        return f"[[{final}|{match['shown']}]]" if match["shown"] else f"[[{final}]]"

    return MARK.sub(renamed, body)


def note_of(noted: Noted, pictures: Pictures, term_ids: Mapping[str, str]) -> dict[str, Any]:
    note = parsed(noted.path.read_text(encoding="utf-8"))
    figures: dict[str, dict[str, Any]] = {}

    def moved(match: re.Match[str]) -> str:
        kept = pictures.kept(noted, match["src"])
        if kept is None:
            return match[0]
        figures[kept[0]] = kept[1]
        return f"![{match['caption']}]({kept[0]})"

    body = IMAGE.sub(moved, renamed_terms(note.body, noted.paper, term_ids))
    return {"title": note.title, "body": body, "figures": figures}


def pipeline_of(day: Day, paper: str) -> dict[str, Any]:
    screened = day.abstract[paper]
    judged = day.main_text.get(paper)
    curated = day.curate.get(paper)
    translated = day.translations.get(paper)
    return {
        "tier": day.pipeline_tier(paper),
        "abstract": {name: screened.get(name) for name in ("interest", "reason", "why", "question")},
        "main_text": None if judged is None else {name: judged.get(name) for name in ("tier", "reason", "why", "answer", "featured_candidate")},
        "curate": None if curated is None else dict(curated),
        "translate": None if translated is None else {"translated": translated.translated, "reason": translated.reason},
    }


def paper_of(day: Day, basic: Mapping[str, Any], composed: Composed, pictures: Pictures) -> dict[str, Any]:
    paper, tier = basic["id"], composed.tiers[basic["id"]]
    judged = day.main_text.get(paper)
    directions = (judged or day.abstract[paper]).get("directions", [])
    related = None
    if day.in_scope(paper):
        abstract = " ".join(basic["abstract"].split()) if tier in WITH_ABSTRACT else None
        related = {"summary": judged and judged["summary"], "abstract": abstract, "abstract_zh": composed.abstracts_zh.get(paper) if tier == RELATED else None}
    notes = {each: note_of(day.notes[paper, each], pictures, composed.term_ids) for each in (FEATURED_TIER, INTERESTED) if (paper, each) in day.notes}
    translated = day.translations.get(paper)
    return {
        "basic": {"id": paper, "version": day.versions[paper], "title": basic["title"], "authors": unicode_of(basic["authors"]), "directions": directions},
        "tier": tier,
        "pipeline": pipeline_of(day, paper),
        "out": {"summary": day.abstract[paper]["summary"]},
        "related": related,
        "interested": {"note": notes[INTERESTED]} if INTERESTED in notes else None,
        "featured": {"note": notes[FEATURED_TIER], "translation": bool(translated and translated.translated)} if FEATURED_TIER in notes else None,
    }


@dataclass(frozen=True, slots=True)
class Marked:
    where: str
    text: str
    figures: Mapping[str, Any] | None


def marked_texts(edition: Mapping[str, Any]) -> list[Marked]:
    texts = [Marked(f"the {tier} guide", text, None) for tier, text in edition["guides"].items() if text]
    for paper in edition["papers"]:
        for tier in (FEATURED_TIER, INTERESTED):
            if paper[tier]:
                note = paper[tier]["note"]
                texts.append(Marked(f"the {tier} note of {paper['basic']['id']}", note["body"], note["figures"]))
    return texts


def text_problems(marked: Marked, terms: Mapping[str, Any], papers: set[str]) -> list[str]:
    where, text = marked.where, marked.text
    problems = [f"{where} marks [[{match['id']}]], which the glossary does not hold" for match in MARK.finditer(text) if match["id"].strip() not in terms]
    for match in MENTION.finditer(text):
        if marked.figures is not None:
            problems.append(f"{where} names a paper, which only a guide may do: [[@{match['id']}]]")
        elif match["id"] not in papers:
            problems.append(f"{where} names [[@{match['id']}]], which is not a paper of this edition")
    problems += [
        f"{where} shows {match['src']}, which is not among its figures" for match in IMAGE.finditer(text) if match["src"] not in (marked.figures or {})
    ]
    for formula in FORMULA.finditer(text):
        display = formula["display"] is not None
        tex = formula["display"] if display else formula["inline"]
        if error := failure(tex, display=display):
            problems.append(f"{where} has a formula KaTeX cannot render: {tex} ({error})")
    return problems


def edition_problems(day: Day, edition: Mapping[str, Any]) -> list[str]:
    papers = {paper["basic"]["id"] for paper in edition["papers"]}
    problems = [problem for marked in marked_texts(edition) for problem in text_problems(marked, edition["terms"], papers)]
    for paper in edition["papers"]:
        basic, translated = paper["basic"], day.translations.get(paper["basic"]["id"])
        if not (paper["featured"] and paper["featured"]["translation"]):
            continue
        if translated is not None and translated.version != basic["version"]:
            problems.append(f"{basic['id']} is marked as translated, but translate translated v{translated.version} and the edition has v{basic['version']}")
        elif translated is None or translated.pdf is None or not (translated.pdf.is_file() or day.elsewhere(translated)):
            problems.append(f"{basic['id']} is marked as translated, but its PDF is neither where translate kept it nor in the bucket of translations")
    return problems


def used_terms(texts: Sequence[Marked], glossary: Mapping[str, Mapping[str, str]]) -> dict[str, dict[str, str]]:
    marked = dict.fromkeys(match["id"].strip() for each in texts for match in MARK.finditer(each.text))
    return {term: {name: glossary[term][name] for name in ("term", "en", "def")} for term in marked if term in glossary}


def assemble(day: Day, composed: Composed, folder: Path, caches: Caches) -> dict[str, Any]:
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    pictures = Pictures(folder, caches, composed.built_at)
    edition: dict[str, Any] = {
        "schema": SCHEMA,
        "date": day.date,
        "built_at": composed.built_at.isoformat(timespec="seconds"),
        "feedback_seq": composed.feedback_seq,
        "sources": dict(composed.sources),
        "guides": dict(composed.guides),
        "terms": {},
        "papers": [paper_of(day, basic, composed, pictures) for basic in day.papers],
    }
    forget_unused(caches.renderings, composed.built_at)
    edition["terms"] = used_terms(marked_texts(edition), composed.glossary)
    if problems := pictures.problems + edition_problems(day, edition):
        raise EditionError(f"the edition of {day.date} cannot be put together:\n" + "\n".join(f"  {problem}" for problem in problems))
    (folder / EDITION_FILE).write_text(json.dumps(edition, ensure_ascii=False) + "\n", encoding="utf-8")
    return edition
