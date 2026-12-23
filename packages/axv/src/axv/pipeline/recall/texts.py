import hashlib
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.progress import status_line
from axv.papers.main_texts import MainText, main_texts
from axv.papers.target import Versioned
from axv.pipeline.runtime.agents.chunks import CHUNKS
from axv.pipeline.runtime.phrases import counted
from axv.pipeline.runtime.runs import Run
from axv.pipeline.versions import VERSION

TEXTS = "papers"
LIST = "papers.md"
BODY_FILE = "paper.md"
APPENDIX_FILE = "appendix.md"
LINE_CHARS = 1000


class TextsError(AxvError):
    pass


def file_lines(paper: str, body: int, appendix: int, *, from_pdf: bool, reading: str = "读完") -> list[str]:
    folder = f"{TEXTS}/{paper}"
    text = f"- 正文：`{folder}/{BODY_FILE}`，{body:,} 字符"
    if from_pdf:
        return [text + "。这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾，判断时可以跳过", "- 附录：没有单独的文件，见上一条"]
    if appendix:
        return [text, f"- 附录：`{folder}/{APPENDIX_FILE}`，{appendix:,} 字符，{reading}正文仍判断不出时才读"]
    return [text, "- 附录：没有"]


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


def write_text(folder: Path, text: MainText) -> None:
    folder.mkdir(parents=True)
    (folder / BODY_FILE).write_text(readable_lines(text.body), encoding="utf-8")
    if text.appendix and not text.from_pdf:
        (folder / APPENDIX_FILE).write_text(readable_lines(text.appendix) + "\n", encoding="utf-8")


def text_digest(folder: Path) -> str:
    digest = hashlib.sha256()
    for name in (BODY_FILE, APPENDIX_FILE):
        if (folder / name).is_file():
            digest.update((folder / name).read_bytes())
    return digest.hexdigest()


def text_digests(part: Run) -> dict[str, dict[str, str]]:
    folders = sorted((part.work / CHUNKS).glob(f"*/{TEXTS}/*/{BODY_FILE}"))
    return {body.parent.name: {"main_text_sha256": text_digest(body.parent)} for body in folders}


def text_folder(main_text: Run, chunk: str, paper: str) -> Path:
    return main_text.work / CHUNKS / chunk / TEXTS / paper


def kept_texts(folder: Path, papers: Sequence[Mapping[str, Any]], config: Path | None, environment: Environment, read: Run | None = None) -> dict[str, bool]:
    for paper in papers:
        chunk = paper.get("chunk")
        if read is not None and chunk and not (folder / paper["id"]).is_dir() and (beside := text_folder(read, chunk, paper["id"])).is_dir():
            shutil.copytree(beside, folder / paper["id"])
    asked = [Versioned(paper["id"], paper[VERSION]) for paper in papers if not (folder / paper["id"]).is_dir()]
    if not asked:
        return {}
    with status_line(environment.stderr, f"Obtaining the main text of {counted(len(asked), 'paper')}") as say:
        texts, missing = main_texts(asked, config, environment, say)
    if missing:
        raise TextsError("the main texts of these papers cannot be obtained: " + "; ".join(f"{paper} ({why})" for paper, why in missing.items()))
    for paper in asked:
        write_text(folder / paper.id, texts[paper.id])
    return {paper.id: texts[paper.id].from_pdf for paper in asked}
