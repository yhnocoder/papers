from pathlib import Path

from axv.pipeline.runtime.agents.chunks import CHUNKS
from axv.pipeline.runtime.runs import Run

TEXTS = "papers"
LIST = "papers.md"
BODY_FILE = "paper.md"
APPENDIX_FILE = "appendix.md"
LINE_CHARS = 1000


def file_lines(paper: str, body: int, appendix: int, *, from_pdf: bool) -> list[str]:
    folder = f"{TEXTS}/{paper}"
    text = f"- 正文：`{folder}/{BODY_FILE}`，{body:,} 字符"
    if from_pdf:
        return [text + "。这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾，判断时可以跳过", "- 附录：没有单独的文件，见上一条"]
    if appendix:
        return [text, f"- 附录：`{folder}/{APPENDIX_FILE}`，{appendix:,} 字符，读完正文仍判断不出时才读"]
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


def text_folder(main_text: Run, chunk: str, paper: str) -> Path:
    return main_text.work / CHUNKS / chunk / TEXTS / paper
