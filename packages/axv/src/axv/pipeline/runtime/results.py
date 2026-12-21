import gzip
import hashlib
import io
import json
import shutil
import tarfile
import tempfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TextIO

from axv.common.buckets import Remote
from axv.common.errors import AxvError
from axv.common.progress import count_bar
from axv.common.uploads import at_once
from axv.pipeline.runtime.agents.judge import LOGS
from axv.pipeline.runtime.runs import RESULTS, RUN, Run, json_text, jsonl_text, read_json, referenced, section, write_whole
from axv.pipeline.runtime.step import Step
from axv.pipeline.runtime.summary import SUMMARY
from axv.skills.checking import PAPERS

RUNS = "runs"
RECORDS = "records"
INPUTS = "inputs.jsonl"
FROM = "from"
PUBLISHED = "published.json"
CODE = "code"
BASE = "base"
SOURCES = "sources"
DAY = "date-"
PASSED = "passed"
UNJUDGED = "unjudged"
JSONL = ".jsonl"
ARCHIVE = ".tar.gz"
PULLING = ".pulling-"
MODEL_SUFFIX = "_model"


class ResultsError(AxvError):
    pass


def day_label(date: str) -> str:
    return f"{DAY}{date}"


def remote_prefix(date: str, step: Step) -> str:
    return f"{RUNS}/{date}/{step.name}/"


def record_key(date: str, step: Step, run: str) -> str:
    return f"{remote_prefix(date, step)}{RECORDS}/{run}{ARCHIVE}"


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def finished(result: Path, step: Step) -> bool:
    summary = result / step.name / SUMMARY
    return summary.is_file() and read_json(summary).get("complete") is True


def whole(result: Path, step: Step) -> bool:
    if not finished(result, step):
        return False
    described = read_json(result / RUN)
    return not described.get("ids") or section(described, step.name).get(BASE) is not None


def latest_whole(folder: Path, step: Step, date: str, besides: Path | None = None) -> Path | None:
    runs = folder / step.stage / RESULTS / day_label(date)
    held = sorted((run for run in runs.iterdir() if (run / RUN).is_file() and run != besides), reverse=True) if runs.is_dir() else []
    return next((run for run in held if whole(run, step)), None)


def rows_of(content: bytes) -> list[dict[str, Any]]:
    return [json.loads(line) for line in content.decode("utf-8").splitlines() if line.strip()]


def models_of(described: Mapping[str, Any], step: Step) -> Any:  # noqa: ANN401
    if "model" in described:
        return described["model"]
    chosen = {key.removesuffix(MODEL_SUFFIX): value for key, value in section(described, step.name).items() if key.endswith(MODEL_SUFFIX)}
    return chosen or None


def archive(files: Mapping[str, bytes]) -> bytes:
    packed = io.BytesIO()
    with gzip.GzipFile(fileobj=packed, mode="wb", mtime=0) as zipped, tarfile.open(fileobj=zipped, mode="w", format=tarfile.PAX_FORMAT) as tar:
        for name in sorted(files):
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(files[name]), 0o644
            tar.addfile(info, io.BytesIO(files[name]))
    return packed.getvalue()


def unpacked(content: bytes) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(content), mode="r:gz") as tar:
        for member in tar.getmembers():
            extracted = tar.extractfile(member) if member.isfile() else None
            if extracted is not None:
                found[member.name] = extracted.read()
    return found


@dataclass(frozen=True, slots=True)
class Published:
    date: str
    step: Step
    run: str
    files: Mapping[str, bytes]
    summary: Mapping[str, Any]
    summary_bytes: bytes
    process: Mapping[str, bytes]

    @property
    def digest(self) -> str:
        return digest(self.summary_bytes)

    @property
    def complete(self) -> bool:
        return self.summary["complete"] is True

    def record(self) -> bytes:
        return archive({**self.files, SUMMARY: self.summary_bytes, **self.process})


@dataclass(slots=True)
class Results:
    steps: Mapping[str, Step]
    folder: Path
    remote: Remote | None
    stderr: TextIO
    from_bucket: bool = False
    made: dict[tuple[Path, str], Published] = field(default_factory=dict[tuple[Path, str], Published])
    pulled: dict[tuple[str, str], Path | None] = field(default_factory=dict[tuple[str, str], Path | None])

    def current(self, step: Step, date: str) -> Path | None:
        if not self.from_bucket:
            return latest_whole(self.folder, step, date)
        if (step.name, date) not in self.pulled:
            self.pulled[step.name, date] = self.pulled_current(step, date)
        return self.pulled[step.name, date]

    def reference(self, result: Path, step: Step) -> dict[str, Any]:
        day = Run.of(result).label.startswith(DAY)
        return {"run": Run.of(result).full_name, "summary": self.published(result, step).digest if day else None}

    def upstreams(self, result: Path, step: Step) -> dict[str, dict[str, Any]]:
        inputs = result / step.name / INPUTS
        if inputs.is_file():
            redone = set(read_json(result / RUN).get("ids") or ())
            rows = [row for row in rows_of(inputs.read_bytes()) if not redone or row.get("id") in redone]
            return {name: dict(held) for row in rows for name, held in section(row, FROM).items()}
        return {
            name: {"run": Run.of(upstream).full_name, "summary": self.published(upstream, self.steps[name]).digest}
            for name, upstream in self.legacy_upstreams(result, step).items()
        }

    def legacy_upstreams(self, result: Path, step: Step) -> dict[str, Path]:
        described = read_json(result / RUN)
        found: dict[str, Path] = {}
        if step.source is not None:
            if (result / step.source.name / SUMMARY).is_file():
                found[step.source.name] = result
            elif described.get("from"):
                found[step.source.name] = referenced(described["from"], self.folder)
        named: Mapping[str, str | None] = section(described, SOURCES) if SOURCES in described else step.sources(result) if step.sources is not None else {}
        for name, held in named.items():
            if held is not None:
                found[name] = referenced(held, self.folder)
        return found

    def published(self, result: Path, step: Step) -> Published:
        key = (result, step.name)
        if key not in self.made:
            self.made[key] = self.made_from(result, step)
        return self.made[key]

    def made_from(self, result: Path, step: Step) -> Published:
        part = result / step.name
        described = read_json(result / RUN)
        date = str(described.get("date"))
        if result.parent.name != day_label(date):
            raise ResultsError(f"{Run.of(result).full_name} judged named papers, not the batch of a day, so it is kept on this machine only")
        kept = part / PUBLISHED
        if kept.is_file():
            summary_bytes = kept.read_bytes()
            summary = json.loads(summary_bytes)
            files = {name: self.cleaned(name, (part / name).read_bytes(), step, summary["papers"], summary["run"]) for name in summary["files"]}
            if changed := [name for name, content in files.items() if digest(content) != summary["files"][name]]:
                raise ResultsError(f"{', '.join(changed)} in {part} changed after the result was published; run the step again to publish another result")
            return Published(date, step, summary["run"], files, summary, summary_bytes, self.process_of(part, step))
        base_result: str | None = section(described, step.name).get(BASE)
        base = None if base_result is None else self.published(referenced(base_result, self.folder), step)
        papers = self.papers_of(part, step, described, base)
        files = {name: self.cleaned(name, content, step, papers, result.name) for name, content in self.result_files(part, step).items()}
        summary = {
            "date": date,
            "stage": step.name,
            "run": result.name,
            "complete": whole(result, step),
            "models": models_of(described, step),
            BASE: None if base is None else base.digest,
            "upstream": self.upstreams(result, step),
            "runs": self.runs_of(result, step.name, papers, base),
            "papers": papers,
            "files": {name: digest(content) for name, content in files.items()},
        }
        summary_bytes = json_text(summary).encode()
        return Published(date, step, result.name, files, summary, summary_bytes, self.process_of(part, step))

    def result_files(self, part: Path, step: Step) -> dict[str, bytes]:
        found = {path.relative_to(part).as_posix(): path for pattern in step.results for path in sorted(part.glob(pattern)) if path.is_file()}
        return {name: path.read_bytes() for name, path in sorted(found.items())}

    def process_of(self, part: Path, step: Step) -> dict[str, bytes]:
        found = [path for pattern in (INPUTS, f"{LOGS}/**/*", *step.process) for path in sorted(part.glob(pattern)) if path.is_file() and path.stat().st_size]
        return {path.relative_to(part).as_posix(): path.read_bytes() for path in found}

    def papers_of(self, part: Path, step: Step, described: Mapping[str, Any], base: Published | None) -> dict[str, dict[str, Any]]:
        listed = rows_of((part / PAPERS).read_bytes()) if (part / PAPERS).is_file() else []
        judged: set[str] = {row["id"] for row in rows_of((part / step.judged).read_bytes())} if (part / step.judged).is_file() else set()
        redone = set(described.get("ids") or ())
        papers: dict[str, dict[str, Any]] = {}
        for row in listed:
            paper = row["id"]
            carried = base.summary["papers"].get(paper) if base is not None and redone and paper not in redone else None
            papers[paper] = dict(carried) if carried else {"run": part.parent.name, "state": PASSED if paper in judged else UNJUDGED}
        return papers

    def runs_of(self, result: Path, part: str, papers: Mapping[str, Mapping[str, Any]], base: Published | None) -> dict[str, Any]:
        described = read_json(result / RUN)
        code = section(described, CODE)
        summaries = [read_json(path) for path in (result / part / SUMMARY, result / SUMMARY) if path.is_file()]
        finished_at = next((held["finished_at"] for held in summaries if held.get("finished_at")), None)
        own = {"commit": code.get("commit"), "started_at": described.get("started_at"), "finished_at": finished_at}
        others = {} if base is None else dict(base.summary["runs"])
        used = {paper["run"] for paper in papers.values()} | {result.name}
        return {name: own if name == result.name else others[name] for name in sorted(used) if name == result.name or name in others}

    def cleaned(self, name: str, content: bytes, step: Step, papers: Mapping[str, Mapping[str, Any]], run: str) -> bytes:
        if not name.endswith(JSONL):
            return content
        dropped = step.cleared.get(name, ())
        rows = [{key: value for key, value in row.items() if key not in dropped} for row in rows_of(content)]
        if name == step.judged:
            rows = [row if "run" in row else {**row, "run": papers.get(str(row.get("id")), {}).get("run", run)} for row in rows]
        return jsonl_text(rows).encode()

    def pulled_current(self, step: Step, date: str) -> Path | None:
        if self.remote is None:
            return None
        bucket = self.remote.pool
        prefix = remote_prefix(date, step)
        summary_bytes = bucket.get(prefix + SUMMARY)
        if summary_bytes is None:
            return None
        summary = json.loads(summary_bytes)
        if summary["complete"] is not True:
            raise ResultsError(f"{bucket.name}/{prefix} holds a result that is not complete")
        names: list[str] = list(summary["files"])
        with count_bar(self.stderr, f"Pulling {step.title} of {date} from {bucket.name}: run {summary['run']}") as report:
            contents = at_once(lambda name: bucket.get(prefix + name), names, report)
        files: dict[str, bytes] = {}
        for name, content in zip(names, contents, strict=True):
            if content is None or digest(content) != summary["files"][name]:
                raise ResultsError(f"{bucket.name}/{prefix}{name} is not the file {SUMMARY} names; the result is being written, or its writing broke off")
            files[name] = content
        self.stderr.write(f"Pulled {step.title} of {date} from {bucket.name}: run {summary['run']}\n")
        return self.materialized(step, summary, summary_bytes, files)

    def materialized(self, step: Step, summary: Mapping[str, Any], summary_bytes: bytes, files: Mapping[str, bytes]) -> Path:
        run = Run.at(self.folder, step.stage, day_label(summary["date"]), summary["run"])
        part = run.part(step.name)
        if not ((run.result / RUN).is_file() and whole(run.result, step)):
            if part.result.exists():
                raise ResultsError(f"{part.result} is there already but is not a whole result; move it away to pull {step.title} of {summary['date']}")
            run.result.mkdir(parents=True, exist_ok=True)
            pulling = Path(tempfile.mkdtemp(prefix=PULLING, dir=run.result))
            try:
                for name, content in files.items():
                    (pulling / name).parent.mkdir(parents=True, exist_ok=True)
                    (pulling / name).write_bytes(content)
                (pulling / PUBLISHED).write_bytes(summary_bytes)
                (pulling / SUMMARY).write_text(json_text({"complete": True, "pulled": True}), encoding="utf-8")
                pulling.rename(part.result)
            finally:
                shutil.rmtree(pulling, ignore_errors=True)
            self.described_pulled(run, step, summary)
        return run.result

    def described_pulled(self, run: Run, step: Step, summary: Mapping[str, Any]) -> None:
        path = run.result / RUN
        described: dict[str, Any] = read_json(path) if path.is_file() else {"date": summary["date"], "steps": [], "pulled": True}
        own = section(summary["runs"], summary["run"])
        described["steps"] = [name for name in self.steps if name in {*described["steps"], step.name}]
        described.setdefault("started_at", own.get("started_at"))
        described.setdefault(CODE, {"commit": own["commit"], "dirty": False} if own.get("commit") else None)
        described["papers"] = max(described.get("papers", 0), len(summary["papers"]))
        models = summary["models"]
        described[step.name] = {f"{name}{MODEL_SUFFIX}": model for name, model in section(summary, "models").items()}
        if isinstance(models, str):
            described["model"] = models
        path.write_text(json_text(described), encoding="utf-8")


def merged_rows(own: Path, base: Path, redone: Sequence[str]) -> None:
    if not base.is_file():
        return
    mine = {row["id"]: row for row in rows_of(own.read_bytes())} if own.is_file() else {}
    rows = [mine.pop(row["id"]) if row["id"] in mine else row for row in rows_of(base.read_bytes()) if row["id"] not in redone or row["id"] in mine]
    write_whole(own, jsonl_text([*rows, *mine.values()]))


def rows_carried(*names: str) -> Callable[[Run, Run, Sequence[str]], None]:
    def carry(part: Run, base: Run, redone: Sequence[str]) -> None:
        for name in (*names, INPUTS):
            merged_rows(part.result / name, base.result / name, redone)

    return carry


def carried_folders(own: Path, base: Path, carried: Callable[[str], bool]) -> None:
    for folder in sorted(base.iterdir()) if base.is_dir() else []:
        if carried(folder.name) and not (own / folder.name).exists():
            if folder.is_dir():
                shutil.copytree(folder, own / folder.name)
            else:
                own.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(folder, own / folder.name)


def carried_over(run: Run, step: Step) -> None:
    described = read_json(run.result / RUN)
    base: str | None = section(described, step.name).get(BASE)
    redone: list[str] | None = described.get("ids")
    if base is not None and redone and step.carry is not None:
        step.carry(run.part(step.name), Run.of(referenced(base, run.folder)).part(step.name), redone)
