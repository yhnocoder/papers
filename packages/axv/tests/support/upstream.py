import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from support.edits import rows_in
from support.recalling import FIXTURES, cached_at_catalog_version, recall, text

TWO_STEPS = FIXTURES / "two-steps"
CURATE_FIXTURES = FIXTURES.parent / "curate"
FIRST_STEP = {row["id"]: row for row in rows_in(TWO_STEPS / "abstract.judged.jsonl")}
SECOND_STEP = {row["id"]: row for row in rows_in(TWO_STEPS / "main-text.judged.jsonl")}
REVIEWED = rows_in(CURATE_FIXTURES / "review" / "judged.jsonl")
PICKED = rows_in(CURATE_FIXTURES / "pick" / "judged.jsonl")
UNSURE, WANTED = "2606.05769", "2606.06477"
CANDIDATE = SECOND_STEP[WANTED]
INTERESTED = SECOND_STEP[UNSURE] | {"tier": "interested", "reason": "solid", "featured_candidate": False}
KEPT_BY_REVIEW = next(row for row in REVIEWED if row["tier"] == "interested") | {"id": WANTED}
PROMOTED = next(row for row in REVIEWED if row["tier"] == "featured") | {"id": WANTED}
KEPT = next(row for row in PICKED if row["tier"] == "interested") | {"id": UNSURE}
CHOSEN = next(row for row in PICKED if row["tier"] == "featured") | {"id": UNSURE}
MADE_ONCE: dict[str, tuple[tempfile.TemporaryDirectory[str], str]] = {}


def made_once(tmp_path, make, *inputs):
    key = json.dumps([make.__qualname__, inputs], sort_keys=True)
    if key not in MADE_ONCE:
        kept = tempfile.TemporaryDirectory()
        MADE_ONCE[key] = (kept, json.dumps(make(Path(kept.name).resolve(), *inputs)))
    kept, result = MADE_ONCE[key]
    origin, copy = str(Path(kept.name).resolve()), str(tmp_path)
    shutil.copytree(origin, copy, dirs_exist_ok=True)
    for path in tmp_path.rglob("*"):
        if path.is_file() and origin.encode() in (content := path.read_bytes()):
            path.write_bytes(content.replace(origin.encode(), copy.encode()))
    return json.loads(result.replace(origin, copy))


def judge_through_main_text(folder, abstract_rows, main_text_rows):
    asked = [row["id"] for row in abstract_rows]
    cached_at_catalog_version(folder, *asked)
    plan = {"abstract/01": [text(abstract_rows)], "main-text/01": [text(main_text_rows)]}
    code, stdout, _stderr, _calls = recall(folder, plan, asked=asked, command="run")
    assert code == 0
    summary = json.loads(stdout)
    return {"result": summary["result"], "work": summary["work"]}


@dataclass(frozen=True)
class RunFolders:
    result: Path
    work: Path


def judged_run_through_main_text(tmp_path, rows):
    folders = made_once(tmp_path, judge_through_main_text, [FIRST_STEP[UNSURE], FIRST_STEP[WANTED]], rows)
    return RunFolders(Path(folders["result"]), Path(folders["work"]))


def judged_through_main_text(tmp_path, rows):
    return judged_run_through_main_text(tmp_path, rows).result


def curate_after_main_text(folder, main_text_rows, reviewed, picked):
    judged_through_main_text(folder, main_text_rows)
    answers = {"curate/review": [text(reviewed)], "curate/pick": [text(picked)]}
    code, stdout, _stderr, _calls = recall(folder, answers, asked=[UNSURE, WANTED], command="curate")
    assert code == 0
    return json.loads(stdout)["result"]


def curated(tmp_path):
    return Path(made_once(tmp_path, curate_after_main_text, [INTERESTED, CANDIDATE], [PROMOTED], [KEPT]))
