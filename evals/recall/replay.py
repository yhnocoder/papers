import argparse
import shutil
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

from axv.cli import real_environment
from axv.pipeline.flow import FLOW
from axv.pipeline.recall import commands, main_text
from axv.pipeline.recall.texts import LIST, TEXTS, text_digests
from axv.pipeline.runtime.agents import judge
from axv.pipeline.runtime.agents.chunks import chunk_folders, write_chunks
from axv.pipeline.runtime.runs import Run, read_json, read_jsonl
from axv.pipeline.runtime.step import Given, Papers, Taken
from axv.skills.checking import PAPERS


def replay(source: Path, options: argparse.Namespace) -> int:
    run = Run.of(source.resolve())
    saved = run.part(main_text.NAME)
    config = read_json(run.result / "run.json")
    rows = read_jsonl(saved.result / PAPERS)
    inputs = read_jsonl(saved.result / "inputs.jsonl")
    chunks = chunk_folders(saved)
    by_id = {row["id"]: row for row in rows}
    ids = [row["id"] for row in rows]
    if not ids or [row["id"] for folder in chunks for row in read_jsonl(folder / PAPERS)] != ids:
        raise ValueError("The saved chunks must cover all papers in order")
    expected = {row["id"]: {"main_text_sha256": row["main_text_sha256"]} for row in inputs}
    if text_digests(saved) != expected:
        raise ValueError("Saved paper text differs from inputs.jsonl")

    def take(_given: Given) -> Taken:
        return Taken([{key: row[key] for key in (*main_text.CHUNK_FIELDS, "version")} for row in rows])

    def write(folder: Path, original: Path) -> None:
        shutil.copyfile(original / PAPERS, folder / PAPERS)
        shutil.copytree(original / TEXTS, folder / TEXTS)
        papers = [by_id[row["id"]] for row in read_jsonl(folder / PAPERS)]
        (folder / LIST).write_text(main_text.listing(folder, papers), encoding="utf-8")

    def prepare(part: Run, _papers: Papers, _chosen: Mapping[str, Any], _given: Given) -> None:
        write_chunks(part, main_text.NAME, rows, chunks, write)
        if text_digests(part) != expected:
            raise ValueError("Copied paper text differs from inputs.jsonl")

    step = replace(main_text.STEP, take=take, prepare=prepare)
    flow = replace(FLOW, commands={**FLOW.commands, "recall": (*FLOW.commands["recall"][:-1], step)})
    parser = argparse.ArgumentParser()
    commands.configure(parser.add_subparsers(), flow)
    args = ["recall", "--step", main_text.NAME, "--model", config["model"]]
    for key in ("chunk_size", "chunk_chars"):
        if (value := config["main-text"].get(key)) is not None:
            args.extend(["--main-text-" + key.replace("_", "-"), str(value)])
    args.extend(ids)
    if options.dry_run:
        args.append("--dry-run")
    parsed = parser.parse_args(args)
    judge.ATTEMPTS = 1
    return parsed.run(parsed, real_environment())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Judge the saved main-text chunks once with the current recall skill.")
    parser.add_argument("run", type=Path)
    parser.add_argument("--dry-run", action="store_true")
    options = parser.parse_args()
    raise SystemExit(replay(options.run, options))
