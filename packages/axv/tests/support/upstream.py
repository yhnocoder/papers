import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from support.edits import rows_in
from support.recalling import FIXTURES, cached_at_catalog_version, recall, text
from support.served import Arxiv

TWO_STEPS = FIXTURES / "two-steps"
CURATE_FIXTURES = FIXTURES.parent / "curate"
FIRST_STEP = {row["id"]: row for row in rows_in(TWO_STEPS / "abstract.judged.jsonl")}
SECOND_STEP = {row["id"]: row for row in rows_in(TWO_STEPS / "main-text.judged.jsonl")}
REVIEWED = rows_in(CURATE_FIXTURES / "review" / "judged.jsonl")
PICKED = rows_in(CURATE_FIXTURES / "pick" / "judged.jsonl")
UNSURE, WANTED = "2606.05769", "2606.06477"
DAY = "2026-06-05"
DAY_ROWS = [FIRST_STEP.get(row["id"], row) for row in rows_in(FIXTURES / "batch-2026-06-05.judged.jsonl")]
WITHOUT_TEXT = ("2606.05489v1", "2606.05817v1", "2606.06492v2", "2606.05342v2")
ABSTRACTS = {f"abstract/{number:02d}": [text(DAY_ROWS[start : start + 6])] for number, start in enumerate(range(0, len(DAY_ROWS), 6), 1)}
CANDIDATE = SECOND_STEP[WANTED] | {"featured_candidate": True, "reason": "interesting"}
INTERESTED = SECOND_STEP[UNSURE] | {"tier": "interested", "reason": "solid", "featured_candidate": False}
KEPT_BY_REVIEW = next(row for row in REVIEWED if row["tier"] == "interested") | {"id": WANTED}
PROMOTED = next(row for row in REVIEWED if row["tier"] == "featured") | {"id": WANTED}
KEPT = next(row for row in PICKED if row["tier"] == "interested") | {"id": UNSURE}
CHOSEN = next(row for row in PICKED if row["tier"] == "featured") | {"id": UNSURE}
MADE_ONCE: dict[str, tuple[tempfile.TemporaryDirectory[str], str]] = {}
PROGRAMS = "bin"


def made_once(tmp_path, make, *inputs):
    key = json.dumps([make.__qualname__, inputs], sort_keys=True)
    if key not in MADE_ONCE:
        kept = tempfile.TemporaryDirectory()
        MADE_ONCE[key] = (kept, json.dumps(make(Path(kept.name).resolve(), *inputs)))
    kept, result = MADE_ONCE[key]
    origin = Path(kept.name).resolve()
    shutil.copytree(origin, tmp_path, ignore=lambda folder, _names: [PROGRAMS] if Path(folder) == origin else [], dirs_exist_ok=True)
    holding = [path.relative_to(tmp_path) for path in tmp_path.rglob("*") if path.is_file() and str(origin).encode() in path.read_bytes()]
    assert not holding, f"{', '.join(map(str, holding))} still name the folder they were made in"
    return json.loads(result)


def judge_through_main_text(folder, main_text_rows):
    cached_at_catalog_version(folder, UNSURE, WANTED)
    order = [row["id"] for row in DAY_ROWS]
    ordered = sorted(main_text_rows, key=lambda row: order.index(row["id"]))
    current = [{k: v for k, v in row.items() if k != "featured_candidate"} | {"reason": None} if "featured_candidate" in row else row for row in ordered]
    plan = ABSTRACTS | {"main-text/01": [text(current)]}
    ran = recall(folder, plan, asked=[DAY], command="run", arxiv=Arxiv().without(*WITHOUT_TEXT))
    assert ran.code == 0, ran.stderr
    summary = json.loads(ran.stdout)
    if current != ordered:
        judgments = folder / summary["result"] / "main-text" / "judgments.jsonl"
        judgments.write_text(text([row | {"chunk": "01"} for row in ordered]))
    return {"result": summary["result"], "work": summary["work"]}


@dataclass(frozen=True)
class RunFolders:
    result: Path
    work: Path


def judged_run_through_main_text(tmp_path, rows):
    folders = made_once(tmp_path, judge_through_main_text, rows)
    return RunFolders(tmp_path / folders["result"], tmp_path / folders["work"])


def judged_through_main_text(tmp_path, rows):
    return judged_run_through_main_text(tmp_path, rows).result


def curate_after_main_text(folder, main_text_rows, reviewed, picked):
    judged_through_main_text(folder, main_text_rows)
    answers = {"curate/review": [text(reviewed)], "curate/pick": [text(picked)]}
    ran = recall(folder, answers, asked=[DAY], command="curate")
    assert ran.code == 0, ran.stderr
    return json.loads(ran.stdout)["result"]


def curated(tmp_path):
    return tmp_path / made_once(tmp_path, curate_after_main_text, [INTERESTED, CANDIDATE], [PROMOTED], [KEPT])
