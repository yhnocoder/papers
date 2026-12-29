import re
import sys
from pathlib import Path


def pages(article: str):
    blocks = []
    for block in re.split(r"\n[ \t]*\n+|\n(?=#{1,6} )", article.strip()):
        heading, _, rest = block.partition("\n")
        if re.match(r"^#{1,6} ", heading):
            yield "\n\n".join([*blocks, heading])
            blocks = []
            if not rest:
                continue
            block = rest
        blocks.append(block)
        if block.startswith("![") or sum(map(len, blocks)) >= 450:
            yield "\n\n".join(blocks)
            blocks = []
    if blocks:
        yield "\n\n".join(blocks)


if __name__ == "__main__":
    paper, number = sys.argv[1:]
    text = (Path("notes") / paper / "draft.md").read_text(encoding="utf-8")
    parts = list(pages(text))
    print(parts[int(number) - 1])
    print(f"\n〔第 {number} 段，共 {len(parts)} 段〕")
