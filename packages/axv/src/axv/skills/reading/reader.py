import json
import shutil
import sys
from pathlib import Path
from typing import Any

from note import Image, Note, parsed
from render import render, rendering_of, seen

DRAFT = "drafts/draft.md"
GLOSSARY = "glossary.json"
JUDGED = "judged.jsonl"
PAPERS = "papers.jsonl"
READER = "reader"
FIGURES = "figures"
RENDERED = {".svg"}
TASK = "工作目录是 {folder}，下面的路径都相对于它。读 .skills/reading/reader.md，按它试读 reader/ 里的笔记。"


class NotReadyError(Exception):
    pass


def lines_of(path: Path) -> list[Any]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def offered_figures(folder: Path) -> dict[str, str]:
    return {str(figure["url"]): str(figure["file"]) for paper in lines_of(folder / PAPERS) for figure in paper.get("figures", [])}


def known_terms(folder: Path) -> dict[str, Any]:
    terms = {term["id"]: term for term in json.loads((folder / GLOSSARY).read_text(encoding="utf-8"))["terms"]}
    if (folder / JUDGED).is_file():
        for row in lines_of(folder / JUDGED):
            terms |= {term["id"]: term for term in row.get("terms", [])}
    return terms


def source_of(folder: Path, image: Image, offered: dict[str, str]) -> Path:
    if image.src in offered:
        return folder / offered[image.src]
    if image.drawn:
        return folder / image.src
    raise NotReadyError(f"{DRAFT} 第 {image.line} 行的图（{image.src}）不是 papers.md 列出的图，也不是 figures/ 下自己画的图")


def shown_figure(source: Path) -> Path:
    if source.suffix not in RENDERED:
        return source
    if not seen(source):
        try:
            render(source)
        except (OSError, ValueError) as error:
            raise NotReadyError(f"{source.name} 渲染失败（{error}）") from error
    return rendering_of(source)


def copied_figures(folder: Path, note: Note, reader: Path) -> dict[str, str]:
    offered = offered_figures(folder)
    shown: dict[str, str] = {}
    for image in note.images:
        source = source_of(folder, image, offered)
        if not source.is_file():
            raise NotReadyError(f"{DRAFT} 第 {image.line} 行的图（{image.src}）找不到文件 {source.relative_to(folder)}")
        figure = shown_figure(source)
        target = f"{FIGURES}/{figure.name}"
        if target in shown.values() and shown.get(image.src) != target:
            raise NotReadyError(f"{DRAFT} 里有两张不同的图都叫 {figure.name}，给自己画的图换个文件名")
        shutil.copyfile(figure, reader / target)
        shown[image.src] = target
    return shown


def marked_terms(folder: Path, note: Note) -> list[Any]:
    known = known_terms(folder)
    marked = list(dict.fromkeys(note.marks))
    if missing := [mark for mark in marked if mark not in known]:
        named = "、".join(f"[[{mark}]]" for mark in missing)
        raise NotReadyError(f"{DRAFT} 里的 {named} 在 {GLOSSARY} 和 {JUDGED} 的 terms 里都查不到；新起的术语先写进 {JUDGED}")
    return [known[mark] for mark in marked]


def prepared(folder: Path) -> str:
    if not (folder / DRAFT).is_file():
        raise NotReadyError(f"还没有 {DRAFT}")
    text = (folder / DRAFT).read_text(encoding="utf-8")
    note = parsed(text)
    if note.title is None:
        raise NotReadyError(f"{DRAFT} 的第一行要是「# 标题」")
    terms = marked_terms(folder, note)
    reader = folder / READER
    shutil.rmtree(reader, ignore_errors=True)
    (reader / FIGURES).mkdir(parents=True)
    for source, target in copied_figures(folder, note, reader).items():
        text = text.replace(f"]({source})", f"]({target})")
    (reader / "note.md").write_text(text, encoding="utf-8")
    (reader / "terms.json").write_text(json.dumps(terms, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return TASK.format(folder=folder.resolve())


def main() -> None:
    try:
        sys.stdout.write(prepared(Path.cwd()) + "\n")
    except NotReadyError as problem:
        shutil.rmtree(Path.cwd() / READER, ignore_errors=True)
        sys.exit(f"没有准备好 {READER}/：{problem}")


if __name__ == "__main__":
    main()
