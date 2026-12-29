from pathlib import Path


def partition(folder: Path) -> None:
    for paper in list(folder.glob("????.*v*")):
        month = folder / paper.name[:4]
        month.mkdir(exist_ok=True)
        paper.rename(month / paper.name)
