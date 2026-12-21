import argparse
import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, TextIO

from axv.catalog.lookup import CatalogError, catalog_papers
from axv.common.config import VARIABLE
from axv.common.environment import Environment
from axv.common.exits import PAPERS_FAILED, USAGE
from axv.common.help import DescribedHelpFormatter, filled, grouped
from axv.common.progress import Say, status_line
from axv.papers.batch import obtain_each
from axv.papers.library import Library, Obtained, arxiv_library
from axv.papers.rendering import BODY, PARTS, conversion_module
from axv.papers.sources import EXPORT, SOURCES, Source
from axv.papers.target import STDIN, Asked, Local, Paper, TargetError, Versioned, named, parse_target

EXIT_USAGE = USAGE
EXIT_MISSED = PAPERS_FAILED
NAMES = [source.name for source in SOURCES]
PAPER = "an arXiv identifier or an arxiv.org address, without a version for the latest one the catalog lists"


def configure(commands: Any) -> None:  # noqa: ANN401
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--source", type=allowed_sources, default=list(SOURCES), metavar="NAMES", help=f"the sources to use, separated by commas; {', then '.join(NAMES)}"
    )
    shared.add_argument("--refresh", action="store_true", help="download again what the cache already holds")
    shared.add_argument("--dir", type=Path, metavar="DIR", help="the folder the downloads are kept in; otherwise dir in the config, then the axv cache")
    shared.add_argument(
        "--config", type=Path, metavar="PATH", help=f"the config file; otherwise ${VARIABLE}, then the nearest axv.toml upward, then ~/.config/axv.toml"
    )
    paper = commands.add_parser(
        "paper",
        help="download the full text of papers, or convert it to Markdown",
        description=filled("The full text of single papers, outside the stages: download it into the axv cache, or convert it to Markdown."),
        formatter_class=DescribedHelpFormatter,
    )
    papers = paper.add_subparsers(dest="paper_command", metavar="COMMAND")
    fetch = papers.add_parser("fetch", parents=[shared], help="download the full text of papers into the axv cache")
    fetch.add_argument("targets", nargs="+", metavar="TARGET", help=f"{PAPER}; {STDIN} reads one per line")
    fetch.add_argument("--dry-run", action="store_true", help="tell which targets the cache holds and which would be requested, without any request")
    fetch.set_defaults(run=run_fetch)
    markdown = papers.add_parser("md", parents=[shared], help="convert the full text of papers to Markdown, with the formulas as TeX; a pdf becomes plain text")
    markdown.add_argument("targets", nargs="+", metavar="TARGET", help=f"{PAPER}, or an html or pdf file; {STDIN} reads one per line")
    markdown.add_argument(
        "-o", dest="output", type=Path, metavar="DIR", help="write each paper into a folder of its own in DIR; otherwise one paper goes to stdout"
    )
    markdown.add_argument(
        "--parts", type=allowed_parts, metavar="NAMES", help=f"without -o, the parts to print, separated by commas, out of {', '.join(PARTS)}; otherwise {BODY}"
    )
    markdown.set_defaults(run=run_to)
    grouped(paper, papers, (("commands", ("fetch TARGET ...", "md TARGET ...")),))


def allowed_sources(text: str) -> list[Source]:
    chosen = chosen_from(text, NAMES, "sources")
    return [source for source in SOURCES if source.name in chosen]


def allowed_parts(text: str) -> list[str]:
    chosen = chosen_from(text, PARTS, "parts")
    return [part for part in PARTS if part in chosen]


def chosen_from(text: str, known: Sequence[str], what: str) -> set[str]:
    chosen = {name.strip() for name in text.split(",") if name.strip()}
    if not chosen or not chosen.issubset(known):
        raise argparse.ArgumentTypeError(f"names {what} out of {', '.join(known)}, separated by commas")
    return chosen


def run_fetch(options: argparse.Namespace, environment: Environment) -> int:
    try:
        parsed = [(text, parse_target(text)) for text in named(options.targets, environment.stdin)]
    except TargetError as error:
        return mistaken(error, environment)
    asked = versioned(parsed, options.config, environment)
    library = library_of(options, environment)
    if options.dry_run:
        return foresee(asked, library, refresh=options.refresh, environment=environment)
    with status_line(environment.stderr, f"Obtaining {len(asked)} papers") as say:
        lines = Lines(environment.stdout, say, len(asked))
        any_missed = obtain_each(
            asked,
            lambda each: lines.obtaining(each, library, refresh=options.refresh),
            lambda each, got: lines.tell(each.text, {"ok": True, **described(got)}),
            lambda each, error: lines.tell(each.text, {"ok": False, "error": str(error)}),
        )
    return EXIT_MISSED if any_missed else 0


def run_to(options: argparse.Namespace, environment: Environment) -> int:
    convert = conversion_module()
    try:
        targets = targets_to_convert(options, environment)
    except TargetError as error:
        return mistaken(error, environment)
    asked = versioned([target for target in targets if not isinstance(target, Local)], options.config, environment)
    library = library_of(options, environment)
    with status_line(environment.stderr, f"Converting {len(targets)} papers") as say:
        lines = Lines(environment.stdout, say, len(targets))
        if options.output is None:
            delivery = convert.ToStream(environment.stdout, environment.stderr, options.parts or [BODY])
        else:
            delivery = convert.ToFolder(environment.directory / options.output, lines.tell)
        conversion = convert.Conversion(delivery)
        for local in targets:
            if isinstance(local, Local):
                say(f"Converting {local.text}")
                conversion.local(local)
        any_missed = obtain_each(
            asked,
            lambda each: lines.obtaining(each, library, refresh=options.refresh),
            lines.converting(conversion.obtained),
            conversion.missed,
        )
    return EXIT_MISSED if any_missed or conversion.any_failed else 0


def targets_to_convert(options: argparse.Namespace, environment: Environment) -> list[tuple[str, Paper] | Local]:
    texts = list(named(options.targets, environment.stdin))
    if options.output is None and (len(texts) != 1 or STDIN in options.targets):
        raise TargetError("without -o, exactly one target named in the command is converted, and its text goes to stdout")
    if options.output is not None and options.parts is not None:
        raise TargetError("--parts chooses what goes to stdout; with -o every part is written")
    return [target_of(text, environment) for text in texts]


def target_of(text: str, environment: Environment) -> tuple[str, Paper] | Local:
    try:
        return text, parse_target(text)
    except TargetError as error:
        path = environment.directory / text
        if path.is_file():
            return Local(text, path)
        raise TargetError(f"{error}; no file of that name exists either") from None


def versioned(parsed: Sequence[tuple[str, Paper]], config: Path | None, environment: Environment) -> list[Asked]:
    unversioned = list(dict.fromkeys(paper.id for _text, paper in parsed if paper.version is None))
    try:
        latest = catalog_papers(unversioned, config, environment) if unversioned else {}
    except CatalogError as error:
        raise CatalogError(f"{error}; a target without a version is obtained at the latest version in the catalog") from None
    return [Asked(text, Versioned(paper.id, paper.version or latest[paper.id]["version"])) for text, paper in parsed]


def mistaken(error: TargetError, environment: Environment) -> int:
    environment.stderr.write(f"axv: {error}\n")
    return EXIT_USAGE


class Lines:
    def __init__(self, stdout: TextIO, say: Say, total: int) -> None:
        self.stdout = stdout
        self.say = say
        self.total = total
        self.told = 0

    def obtaining(self, each: Asked, library: Library, *, refresh: bool) -> Obtained:
        self.say(f"Obtaining {each.paper.name}, after {self.told} of {self.total}")
        return library.obtain(each.paper, refresh=refresh)

    def converting(self, convert: Callable[[Asked, Obtained], None]) -> Callable[[Asked, Obtained], None]:
        def told_and_converted(each: Asked, got: Obtained) -> None:
            whence = "kept in the cache" if got.cached else "just downloaded"
            self.say(f"Converting the {got.source.page} of {got.copy.paper.name} into Markdown, {whence}, after {self.told} of {self.total}")
            convert(each, got)

        return told_and_converted

    def tell(self, text: str, result: Mapping[str, object]) -> None:
        self.told += 1
        emit(self.stdout, {"target": text, **result})


def library_of(options: argparse.Namespace, environment: Environment) -> Library:
    return arxiv_library(options.dir, options.config, options.source, environment)


def foresee(asked: Iterable[Asked], library: Library, *, refresh: bool, environment: Environment) -> int:
    requested = 0
    for each in asked:
        kept = None if refresh else library.kept(each.paper)
        requested += kept is None
        emit(environment.stdout, {"target": each.text, "dry_run": True, **({"cached": False} if kept is None else described(kept))})
    environment.stderr.write(f"{requested} papers would be requested from {EXPORT.host}, {EXPORT.pace}\n")
    return 0


def described(got: Obtained) -> Mapping[str, object]:
    paper = got.copy.paper
    return {"id": paper.id, "version": paper.version, "source": got.source.name, "cached": got.cached, "path": str(got.copy.path)}


def emit(stream: TextIO, line: Mapping[str, object]) -> None:
    stream.write(json.dumps(line, ensure_ascii=False) + "\n")
    stream.flush()
