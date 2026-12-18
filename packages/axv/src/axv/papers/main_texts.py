from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import cast

from axv.common.environment import Environment
from axv.common.errors import AxvError
from axv.common.progress import Say
from axv.papers.batch import obtain_each
from axv.papers.library import Obtained, arxiv_library
from axv.papers.rendering import APPENDIX, BODY, Rendering, conversion_module
from axv.papers.sources import SOURCES
from axv.papers.target import Versioned


@dataclass(frozen=True, slots=True)
class MainText:
    version: int
    body: str
    appendix: str
    from_pdf: bool


def main_texts(papers: Sequence[Versioned], config: Path | None, environment: Environment, say: Say) -> tuple[dict[str, MainText], dict[str, str]]:
    render = cast("Callable[[str, bytes, str], Rendering]", conversion_module().rendered)
    library = arxiv_library(None, config, SOURCES, environment)
    texts: dict[str, MainText] = {}
    missing: dict[str, str] = {}
    done = 0

    def obtain(paper: Versioned) -> Obtained:
        say(f"Obtaining the main text of {paper.name}, after {done} of {len(papers)}")
        return library.obtain(paper, refresh=False)

    def obtained(paper: Versioned, got: Obtained) -> None:
        nonlocal done
        whence = "kept in the cache" if got.cached else "just downloaded"
        say(f"Converting the {got.source.page} of {got.copy.paper.name} into Markdown, {whence}, after {done} of {len(papers)}")
        done += 1
        try:
            rendering = render(got.source.page, got.copy.path.read_bytes(), got.source.canonical(got.copy.paper))
        except AxvError as error:
            missing[paper.id] = str(error)
            return
        parts = rendering.parts
        texts[paper.id] = MainText(paper.version, parts[BODY], parts.get(APPENDIX, "").strip(), from_pdf=APPENDIX not in parts)

    def missed(paper: Versioned, error: AxvError) -> None:
        nonlocal done
        done += 1
        missing[paper.id] = str(error)

    obtain_each(papers, obtain, obtained, missed)
    return texts, missing
