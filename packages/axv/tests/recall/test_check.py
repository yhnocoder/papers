import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axv.recall.skill import CHECK, packaged_guideline, skill_folder

CHUNK = Path(__file__).parent.parent / "fixtures" / "recall" / "chunk"


def checked(*arguments):
    finished = subprocess.run([sys.executable, "-B", str(skill_folder() / CHECK), *map(str, arguments)], capture_output=True, text=True, check=False)  # noqa: S603
    return finished.returncode, finished.stdout + finished.stderr


def judged_rows():
    return [json.loads(line) for line in (CHUNK / "judged.jsonl").read_text().splitlines()]


def chunk_with(tmp_path, rows):
    shutil.copy(CHUNK / "papers.jsonl", tmp_path)
    (tmp_path / "judged.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    return tmp_path


def test_the_output_of_a_real_agent_passes():
    assert checked(CHUNK) == (0, "合格\n")


def unordered(rows):
    return [rows[1], rows[0], *rows[2:]]


def misreasoned(rows):
    return [rows[0] | {"reason": "task_specific", "directions": []}, *rows[1:]]


def sharing_a_draft(rows):
    return [row | {"summary_draft": "提出一种新方法"} for row in rows]


@pytest.mark.parametrize(
    ("broken", "complaint"),
    [
        (lambda rows: rows[:-1], "缺少这些论文：2606."),
        (lambda rows: [*rows, rows[0]], "这些 id 写了不止一行"),
        (unordered, "顺序和 papers.jsonl 不一致，从第 1 行"),
        (misreasoned, "第 1 行（2606.04031）directions："),
        (sharing_a_draft, "12 篇共用同一句 summary_draft"),
    ],
)
def test_each_kind_of_broken_output_is_named(tmp_path, broken, complaint):
    code, output = checked(chunk_with(tmp_path, broken(judged_rows())))
    assert code == 1
    assert complaint in output


def test_a_missing_output_is_named(tmp_path):
    shutil.copy(CHUNK / "papers.jsonl", tmp_path)
    assert checked(tmp_path) == (1, "还没有 judged.jsonl\n")


def test_the_packaged_guideline_passes_and_a_broken_example_in_it_is_named(tmp_path):
    assert checked("--guideline", packaged_guideline()) == (0, "合格\n")
    text = packaged_guideline().read_text()
    example = next(line for line in text.splitlines() if line.startswith('{"id":'))
    broken = json.dumps(json.loads(example) | {"interest": "maybe"}, ensure_ascii=False)
    (tmp_path / "guideline.md").write_text(text.replace(example, broken))
    code, output = checked("--guideline", tmp_path / "guideline.md")
    assert code == 1
    assert "的示例" in output
