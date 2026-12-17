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
from axv.papers.target import Paper


@dataclass(frozen=True, slots=True)
class MainText:
    body: str
    appendix: str
    from_pdf: bool


def main_texts(ids: Sequence[str], config: Path | None, environment: Environment, say: Say) -> tuple[dict[str, MainText], dict[str, str]]:
    render = cast("Callable[[str, bytes, str], Rendering]", conversion_module().rendered)
    library = arxiv_library(None, config, SOURCES, environment)
    texts: dict[str, MainText] = {}
    missing: dict[str, str] = {}
    done = 0

    def obtain(paper: str) -> Obtained:
        say(f"Obtaining the main text of {paper}, after {done} of {len(ids)}")
        return library.obtain(Paper(paper), refresh=False)

    def obtained(paper: str, got: Obtained) -> None:
        nonlocal done
        whence = "kept in the cache" if got.cached else "just downloaded"
        say(f"Converting the {got.source.page} of {paper} into Markdown, {whence}, after {done} of {len(ids)}")
        done += 1
        try:
            rendering = render(got.source.page, got.copy.path.read_bytes(), got.source.canonical(got.copy.paper))
        except AxvError as error:
            missing[paper] = str(error)
            return
        parts = rendering.parts
        texts[paper] = MainText(parts[BODY], parts.get(APPENDIX, "").strip(), from_pdf=APPENDIX not in parts)

    def missed(paper: str, error: AxvError) -> None:
        nonlocal done
        done += 1
        missing[paper] = str(error)

    obtain_each(ids, obtain, obtained, missed)
    return texts, missing
