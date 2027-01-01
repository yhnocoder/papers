import json
import os
import signal
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

import typer

from ..display import working
from .display import Result, failure, show, show_figures
from .fetch import PaperUnavailable, fetch, local
from .paper import Paper, resolve, resolve_many
from .text import ConversionError, Source, Text, convert

commands = typer.Typer(no_args_is_help=True, help="Fetch originals and convert papers to Markdown.")
Targets = Annotated[list[str], typer.Argument(help="arXiv IDs or URLs. Use - for IDs or Catalog JSONL on stdin.")]
Format = Annotated[
    Source | None, typer.Option("--source", help="Require one format. Default: prefer cached files, then HTML.")
]
Refresh = Annotated[bool, typer.Option("--refresh", help="Bypass local and R2 caches.")]
Json = Annotated[bool, typer.Option("--json", help="Print a JSON report. Automatic when piped.")]
FILES = {"body": "paper.md", "appendix": "appendix.md", "references": "references.md"}


def cache_dir(path: Path | None):
    if path is not None:
        os.environ["AXV2_PAPERS_DIR"] = str(path)


Root = Annotated[Path | None, typer.Option("--dir", callback=cache_dir, help="Original file cache directory.")]


def targets_from(args: list[str]) -> list[str]:
    targets = []
    for arg in args:
        if arg != "-":
            targets.append(arg)
            continue
        for number, raw in enumerate(sys.stdin, 1):
            line = raw.strip()
            if line.startswith("{"):
                try:
                    row = json.loads(line)
                    line = Paper(id=row["id"], version=row["version"]).name
                except (KeyError, ValueError, TypeError) as error:
                    raise ValueError(f"stdin line {number}: expected JSON with id and version") from error
            if line:
                targets.append(line)
    return list(dict.fromkeys(targets))


@commands.command("fetch", help="Save original papers to the local cache.")
def fetch_papers(
    targets: Targets,
    source: Format = None,
    refresh: Refresh = False,
    root: Root = None,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Check local files without writing or going online.")
    ] = False,
    as_json: Json = False,
):
    papers = {p.name: p for p in resolve_many(targets_from(targets))}
    rows = []
    for i, paper in enumerate(papers.values(), 1):
        with working(f"{i}/{len(papers)}  {paper.name}", as_json):
            if dry_run:
                choice = None if refresh else local(paper, source)
                if choice is None:
                    rows.append(Result(paper.name, source, "would fetch"))
                    continue
                origin = "local"
            else:
                try:
                    result = fetch(paper, source, refresh=refresh)
                except PaperUnavailable as error:
                    rows.append(failure(paper.name, error))
                    continue
                choice, origin = result.source, result.origin
            path = paper.path(choice)
            rows.append(Result(paper.name, choice, origin, path, path.stat().st_size))
    show(rows, as_json, dry_run)
    if any(row.error for row in rows):
        raise typer.Exit(1)


def markdown(target: Paper | Path, source: Source | None, refresh: bool) -> tuple[Text, Source, str]:
    if isinstance(target, Path):
        kind: Source = "pdf" if target.suffix.lower() == ".pdf" else "html"
        if refresh or (source and source != kind):
            raise ValueError(f"Cannot refresh or change the format of {target}")
        return convert(target, kind), kind, "file"
    result = fetch(target, source, refresh=refresh)
    return target.text(result.source), result.source, result.origin


def md_targets(values: list[str]) -> dict[str, Paper | Path]:
    paths = {
        v: Path(v).expanduser()
        for v in values
        if "://" not in v and Path(v).suffix.lower() in (".html", ".htm", ".pdf")
    }
    papers = iter(resolve_many([v for v in values if v not in paths]))
    items: dict[str, Paper | Path] = {}
    for value in values:
        if path := paths.get(value):
            if not path.is_file():
                raise FileNotFoundError(path)
            name = path.stem
            if name in ("", ".", ".."):
                raise ValueError(f"Invalid file name: {path}")
            target = path
        else:
            target = next(papers)
            name = target.name
        if name in items and items[name] != target:
            raise ValueError(f"Multiple inputs would write {name}")
        items[name] = target
    return items


@commands.command("md", help="Print Markdown for one paper or local HTML/PDF. Use -o for batch export.")
def md(
    targets: Targets,
    source: Format = None,
    refresh: Refresh = False,
    root: Root = None,
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Export each paper into its own directory.")
    ] = None,
    parts: Annotated[
        str | None,
        typer.Option("--parts", help="Comma-separated body,appendix,references. Default: body on stdout, all with -o."),
    ] = None,
    as_json: Json = False,
):
    if as_json and output is None:
        raise typer.BadParameter("--json requires --output")
    selected = [part.strip() for part in parts.split(",")] if parts is not None else list(FILES) if output else ["body"]
    if not set(selected) <= FILES.keys():
        raise typer.BadParameter("--parts accepts body,appendix,references")
    items = md_targets(targets_from(targets))
    if output is None and len(items) != 1:
        raise typer.BadParameter("Provide one paper or use -o DIR for batch export")
    rows = []
    for i, (name, target) in enumerate(items.items(), 1):
        with working(f"{i}/{len(items)}  {name}", as_json):
            try:
                text, kind, origin = markdown(target, source, refresh)
            except (PaperUnavailable, ConversionError) as error:
                rows.append(failure(name, error))
                continue
            chunks = {FILES[part]: getattr(text, part).rstrip() + "\n" for part in selected if getattr(text, part)}
            if not chunks:
                rows.append(failure(name, ConversionError(f"No {','.join(selected)} in {kind.upper()}")))
                continue
            if output is None:
                sys.stdout.write("\n".join(chunks.values()))
                continue
            folder = output / name
            folder.mkdir(parents=True, exist_ok=True)
            size = 0
            for filename, content in chunks.items():
                size += (folder / filename).write_bytes(content.encode())
            rows.append(Result(name, kind, origin, folder, size))
    if output:
        show(rows, as_json)
    if any(row.error for row in rows):
        raise typer.Exit(1)


@commands.command("figures", help="List figures from arXiv HTML, or fetch or preview one by its figure ID.")
def figures(
    target: str,
    fetch_id: Annotated[
        str | None, typer.Option("--fetch", help="Download all original images for this figure.")
    ] = None,
    render_id: Annotated[
        str | None, typer.Option("--render", help="Fetch this figure and render SVG previews.")
    ] = None,
    output: Annotated[
        Path | None, typer.Option("-o", "--output", help="Copy images to DIR/figures for relative Markdown links.")
    ] = None,
    root: Root = None,
    as_json: Json = False,
):
    if render_id and fetch_id:
        raise typer.BadParameter("Choose --fetch or --render")
    selected = render_id or fetch_id
    if output and not selected:
        raise typer.BadParameter("Use -o with --fetch or --render")
    paper = resolve(target)
    with working(f"Reading figures for {paper.name}", as_json):
        paper.fetch("html")
        items = paper.html_text.figures
        if selected:
            items = tuple(item for item in items if item.id == selected)
            if not items:
                raise ValueError(f"{paper.name} has no figure {selected}")
        rows = []
        for fig in items:
            row = asdict(fig)
            if selected:
                row["files"] = fig.prepare(render=bool(render_id), output=output)
            rows.append(row)
    if as_json or not sys.stdout.isatty():
        print(json.dumps({"paper": paper.name, "figures": rows}, ensure_ascii=False))
    else:
        show_figures(paper.name, rows)


@commands.command("translate", help="Translate one paper with Tongtu and print the local Chinese PDF path.")
def translate_paper(paper: str):
    from ..translation import translate

    previous = signal.signal(signal.SIGTERM, signal.default_int_handler)
    try:
        print(translate(paper))
    finally:
        signal.signal(signal.SIGTERM, previous)


@commands.command("feature", help="Write and translate a Featured paper, then print its saved draft folder.")
def feature_paper(paper: str, force: bool = False):
    from ..featured import feature

    print(feature(paper, force=force))


@commands.command("feature-glossary", help="Review terms for saved Featured drafts without publishing.")
def feature_glossary_command(papers: list[str]):
    from ..config import library_dir
    from ..featured import feature_glossary, folder, load_featured
    from ..glossary import snapshot

    root = library_dir()
    reading = [load_featured(p, (folder(p, root) / "current").read_text().strip(), root) for p in resolve_many(papers)]
    result = feature_glossary(reading, snapshot())
    print(result.model_dump_json(indent=2))
