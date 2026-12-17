import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axv.pipeline.runtime.agents.skills import CHECK, keep_skill, packaged_instructions, packaged_taste

CURATE, REVIEW, PICK = "curate", "review", "pick"


def checked(skill, *arguments):
    finished = subprocess.run([sys.executable, "-B", str(skill / CHECK), *map(str, arguments)], capture_output=True, text=True, check=False)  # noqa: S603
    return finished.returncode, finished.stdout + finished.stderr


CURATE_CHUNKS = Path(__file__).parents[2] / "fixtures" / "pipeline" / "curate"


@pytest.fixture(scope="module", params=[REVIEW, PICK])
def curate_skill(request, tmp_path_factory):
    kept = tmp_path_factory.mktemp("kept") / "skill"
    keep_skill(CURATE, request.param, kept, packaged_taste(CURATE), packaged_instructions(CURATE, request.param))
    return request.param, kept


def test_the_curate_output_of_a_real_agent_passes_and_so_do_the_packaged_instructions(curate_skill):
    role, kept = curate_skill
    assert checked(kept, CURATE_CHUNKS / role) == (0, "合格\n")
    assert (kept / "taste.md").read_text() == packaged_taste(CURATE).read_text()
    assert checked(kept, "--guideline", packaged_taste(CURATE), packaged_instructions(CURATE, role)) == (0, "合格\n")


@pytest.mark.parametrize(
    ("role", "change", "complaint"),
    [
        (REVIEW, lambda rows: [rows[0] | {"tier": "noted"}, *rows[1:]], "第 1 行（2612.16829）整行：Input tag 'noted'"),
        (REVIEW, lambda rows: [rows[0] | {"why": None}, *rows[1:]], "第 1 行（2612.16829）why："),
        (REVIEW, lambda rows: [rows[0] | {"tier": "related"}, *rows[1:]], "第 1 行（2612.16829）整行：Input tag 'related'"),
        (PICK, lambda rows: [rows[0] | {"why": None}, *rows[1:]], "第 1 行（2612.16055）why："),
        (PICK, lambda rows: [rows[0], rows[1] | {"why": None}, *rows[2:]], "第 2 行（2606.23700）why："),
        (PICK, lambda rows: [*rows[:2], rows[2] | {"why": None}, rows[3]], "第 3 行（2606.05405）why："),
        (PICK, lambda rows: [rows[0] | {"read_main_text": False}, *rows[1:]], "第 1 行（2612.16055）整行：read_main_text 要写 true 或 false"),
        (PICK, lambda rows: [*rows[:2], {k: v for k, v in rows[2].items() if k != "read_main_text"}, rows[3]], "第 3 行（2606.05405）整行：read_main_text"),
        (PICK, lambda rows: [rows[0], rows[1] | {"tier": "related"}, *rows[2:]], "第 2 行（2606.23700）整行："),
    ],
)
def test_each_kind_of_broken_curate_output_is_named(tmp_path, role, change, complaint):
    kept = tmp_path / "skill"
    keep_skill(CURATE, role, kept, packaged_taste(CURATE), packaged_instructions(CURATE, role))
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    shutil.copy(CURATE_CHUNKS / role / "papers.jsonl", chunk)
    rows = [json.loads(line) for line in (CURATE_CHUNKS / role / "judged.jsonl").read_text().splitlines()]
    (chunk / "judged.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in change(rows)))
    code, output = checked(kept, chunk)
    assert code == 1
    assert complaint in output
