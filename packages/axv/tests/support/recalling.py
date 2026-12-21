import fcntl
import hashlib
import json
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path

from support.configs import written_config
from support.edits import rows_in
from support.programs import calls_of, faked
from support.running import run
from support.served import Arxiv

from axv.catalog.lookup import named_papers

FIXTURES = Path(__file__).parent.parent / "fixtures" / "pipeline" / "recall"
CATALOG = Path(__file__).parent.parent / "fixtures" / "batch" / "catalog"
AGENT_LOGS = Path(__file__).parent.parent / "fixtures" / "pipeline" / "runtime" / "agents"
IDS = [json.loads(line)["id"] for line in (FIXTURES / "chunk" / "papers.jsonl").read_text().splitlines()]
LABEL = "papers-" + hashlib.sha256(" ".join(sorted(IDS)).encode()).hexdigest()[:8]
RUN = f"{LABEL}/20261214T093000Z"
SETTINGS = {"pipeline": {"dir": "."}, "recall": {"abstract": {"chunk_size": 6}}, "catalog": {"dir": CATALOG}}


@contextmanager
def still_at_work(work):
    with (work / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def rows():
    return rows_in(FIXTURES / "chunk" / "judged.jsonl")


def text(judged):
    return "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in judged)


GOOD_FIRST, GOOD_SECOND = text(rows()[:6]), text(rows()[6:])
BROKEN_FIRST = text([rows()[0] | {"interest": "maybe"}, *rows()[1:6]])
LIMIT = {"exit": 4, "stderr": "usage limit reached"}
REJECTED = {"exit": 2, "stderr": "agentrun: the sandbox cannot start", "end": {"type": "end", "status": "rejected", "detail": "the sandbox cannot start"}}
UNKNOWN_MODEL = {
    "exit": 1,
    "stderr": (AGENT_LOGS / "unknown-model.stderr.txt").read_text(),
    "end": json.loads((AGENT_LOGS / "unknown-model.end.jsonl").read_text()),
}


def ran_in(tmp_path, *arguments, arxiv=None, stdout=None, **given):
    return run(arguments, tmp_path, tmp_path / "home", site=arxiv or Arxiv(), programs=tmp_path / "bin", stdout=stdout, **given)


def planned(plan):
    return {key if "/" in key else f"abstract/{key}": answers for key, answers in plan.items()}


def fake_agentrun(tmp_path, plan):
    return faked(tmp_path / "bin", "agentrun", planned(plan))


def agentrun_calls(tmp_path):
    return calls_of(tmp_path / "bin", "agentrun")


def recall(tmp_path, plan, *arguments, asked=IDS, command="abstract", arxiv=None):
    if plan is not None:
        fake_agentrun(tmp_path, plan)
    if not (tmp_path / "axv.toml").exists():
        written_config(tmp_path / "axv.toml", SETTINGS)
    words = {"run": ["recall"], "abstract": ["recall", "--step", "abstract"], "main-text": ["recall", "--step", "main-text"]}.get(command, [command])
    ran = ran_in(tmp_path, *words, *asked, "--concurrency", "1", *arguments, arxiv=arxiv)
    return replace(ran, calls=agentrun_calls(tmp_path))


def result_of(tmp_path, name=RUN):
    return tmp_path / "recall" / "runs" / name


def judged_ids(run, step="abstract"):
    return [row["id"] for row in rows_in(run / step / "judgments.jsonl")]


def cached(tmp_path, *names):
    for name in names:
        kept = tmp_path / "home" / ".cache" / "axv" / "papers" / name
        kept.mkdir(parents=True, exist_ok=True)
        for original in (FIXTURES / "texts" / name).iterdir():
            (kept / original.name).write_bytes(original.read_bytes())


def cached_at_catalog_version(tmp_path, *ids):
    listed = named_papers(sorted(CATALOG.rglob("*.parquet")), ids)
    for paper in ids:
        [saved] = (FIXTURES / "texts").glob(f"{paper}v*")
        kept = tmp_path / "home" / ".cache" / "axv" / "papers" / f"{paper}v{listed[paper]['version']}"
        kept.mkdir(parents=True, exist_ok=True)
        for original in saved.iterdir():
            (kept / original.name).write_bytes(original.read_bytes())
