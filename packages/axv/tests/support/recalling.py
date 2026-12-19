import fcntl
import hashlib
import io
import json
import re
import shutil
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from support import offline
from support.boundary import watch
from support.served import Arxiv

from axv.catalog.lookup import named_papers
from axv.cli import main

FIXTURES = Path(__file__).parent.parent / "fixtures" / "pipeline" / "recall"
CATALOG = Path(__file__).parent.parent / "fixtures" / "batch" / "catalog"
AGENT_LOGS = Path(__file__).parent.parent / "fixtures" / "pipeline" / "runtime" / "agents"
IDS = [json.loads(line)["id"] for line in (FIXTURES / "chunk" / "papers.jsonl").read_text().splitlines()]
LABEL = "papers-" + hashlib.sha256(" ".join(sorted(IDS)).encode()).hexdigest()[:8]
RUN = f"{LABEL}/20261214T093000Z"
CONFIG = f'[pipeline]\ndir = "."\n\n[recall.abstract]\nchunk_size = 6\n\n[catalog]\ndir = "{CATALOG}"\n'
FAKE_AGENTRUN = """#!{python}
import json, sys
from pathlib import Path
here = Path(__file__).parent
chunk = Path(sys.argv[sys.argv.index("--cwd") + 1])
step = chunk.parent.parent.name
with (here / "calls.jsonl").open("a") as calls:
    files = sorted(str(p.relative_to(chunk)) for p in chunk.rglob("*") if p.is_file())
    calls.write(json.dumps({{"step": step, "chunk": chunk.name, "argv": sys.argv[1:], "files": files}}) + "\\n")
plan = json.loads((here / "plan.json").read_text())
answers = plan.get(f"{{step}}/{{chunk.name}}")
if not answers:
    with (here / "unprepared").open("a") as problems:
        problems.write(f"agentrun was started for {{step}}/{{chunk.name}}, for which the plan holds no answer\\n")
    sys.exit(97)
answer = answers.pop(0)
(here / "plan.json").write_text(json.dumps(plan))
if isinstance(answer, str):
    answer = {{"judged": answer}}
for name, content in answer.get("files", {{}}).items():
    (chunk / name).parent.mkdir(parents=True, exist_ok=True)
    (chunk / name).write_text(content)
if "judged" in answer:
    (chunk / "judged.jsonl").write_text(answer["judged"])
sys.stderr.write(answer.get("stderr", ""))
print(json.dumps(answer.get("end", {{"type": "end", "status": "finished"}})))
sys.exit(answer.get("exit", 0))
"""


class Terminal(io.StringIO):
    def isatty(self):
        return True


def plain_lines(shown):
    return [" ".join(line.split()) for line in re.sub(r"\x1b\[[0-9;]*m", "", shown).splitlines()]


@contextmanager
def still_at_work(work):
    with (work / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def rows():
    return [json.loads(line) for line in (FIXTURES / "chunk" / "judged.jsonl").read_text().splitlines()]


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


def environment(tmp_path, stdout=None, stderr=None, arxiv=None):
    variables = {"PATH": str(tmp_path / "bin")}
    streams = {"stdout": stdout or io.StringIO(), "stderr": stderr or io.StringIO()}
    return offline.environment(tmp_path, tmp_path / "home", variables=variables, fetch=(arxiv or Arxiv()).fetch, **streams)


def planned(plan):
    return {key if "/" in key else f"abstract/{key}": answers for key, answers in plan.items()}


def fake_agentrun(tmp_path, plan):
    bin_folder = tmp_path / "bin"
    bin_folder.mkdir(exist_ok=True)
    (bin_folder / "calls.jsonl").unlink(missing_ok=True)
    (bin_folder / "calls.jsonl").touch()
    fake = bin_folder / "agentrun"
    fake.write_text(FAKE_AGENTRUN.format(python=sys.executable))
    fake.chmod(0o755)
    (bin_folder / "plan.json").write_text(json.dumps(planned(plan)))
    watch(bin_folder / "unprepared")
    return fake


def recall(tmp_path, plan, *arguments, asked=IDS, command="abstract", arxiv=None):
    bin_folder = tmp_path / "bin"
    if plan is not None:
        fake_agentrun(tmp_path, plan)
    if not (tmp_path / "axv.toml").exists():
        (tmp_path / "axv.toml").write_text(CONFIG)
    stdout, stderr = io.StringIO(), io.StringIO()
    words = [command] if command in ("curate", "reading") else ["recall", command]
    code = main([*words, *asked, "--concurrency", "1", *arguments], environment(tmp_path, stdout, stderr, arxiv))
    calls = [json.loads(line) for line in (bin_folder / "calls.jsonl").read_text().splitlines()]
    return code, stdout.getvalue(), stderr.getvalue(), calls


def result_of(tmp_path, name=RUN):
    return tmp_path / "recall" / "runs" / name


def judged_ids(run, step="abstract"):
    return [row["id"] for row in map(json.loads, (run / step / "judgments.jsonl").read_text().splitlines())]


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


MADE_ONCE: dict[str, tuple[tempfile.TemporaryDirectory[str], str]] = {}


def made_once(tmp_path, name, make):
    if name not in MADE_ONCE:
        kept = tempfile.TemporaryDirectory()
        MADE_ONCE[name] = (kept, str(make(Path(kept.name).resolve())))
    kept, result = MADE_ONCE[name]
    origin, copy = str(Path(kept.name).resolve()), str(tmp_path)
    shutil.copytree(origin, copy, dirs_exist_ok=True)
    for path in tmp_path.rglob("*"):
        if path.is_file() and origin.encode() in (content := path.read_bytes()):
            path.write_bytes(content.replace(origin.encode(), copy.encode()))
    return Path(result.replace(origin, copy))
