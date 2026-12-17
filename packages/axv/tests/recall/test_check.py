import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from axv.recall.skill import ABSTRACT, CHECK, CURATE, MAIN_TEXT, PICK, REVIEW, keep_skill, packaged_instructions, packaged_taste

CHUNK = Path(__file__).parent.parent / "fixtures" / "recall" / "chunk"


@pytest.fixture(scope="module")
def skill(tmp_path_factory):
    kept = tmp_path_factory.mktemp("kept") / "skill"
    keep_skill(ABSTRACT, ABSTRACT, kept, packaged_taste(), packaged_instructions(ABSTRACT))
    return kept


def checked(skill, *arguments):
    finished = subprocess.run([sys.executable, "-B", str(skill / CHECK), *map(str, arguments)], capture_output=True, text=True, check=False)  # noqa: S603
    return finished.returncode, finished.stdout + finished.stderr


def judged_rows():
    return [json.loads(line) for line in (CHUNK / "judged.jsonl").read_text().splitlines()]


def chunk_with(tmp_path, rows):
    shutil.copy(CHUNK / "papers.jsonl", tmp_path)
    (tmp_path / "judged.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    return tmp_path


def test_the_output_of_a_real_agent_passes(skill):
    assert checked(skill, CHUNK) == (0, "合格\n")


def unordered(rows):
    return [rows[1], rows[0], *rows[2:]]


def misreasoned(rows):
    return [rows[0] | {"reason": "generality", "directions": []}, *rows[1:]]


def directed_too_early(rows):
    return [rows[0] | {"directions": ["model"]}, *rows[1:]]


def sharing_a_draft(rows):
    return [row | {"summary": "提出一种新方法"} for row in rows]


@pytest.mark.parametrize(
    ("broken", "complaint"),
    [
        (lambda rows: rows[:-1], "缺少这些论文：2606."),
        (lambda rows: [*rows, rows[0]], "这些 id 写了不止一行"),
        (unordered, "顺序和 papers.jsonl 不一致，从第 1 行"),
        (misreasoned, "第 1 行（2606.04031）整行：Value error, reason 是 generality，"),
        (directed_too_early, "第 1 行（2606.04031）整行：Value error, reason 是 field，"),
        (sharing_a_draft, "12 篇共用同一句 summary"),
    ],
)
def test_each_kind_of_broken_output_is_named(skill, tmp_path, broken, complaint):
    code, output = checked(skill, chunk_with(tmp_path, broken(judged_rows())))
    assert code == 1
    assert complaint in output


def test_a_missing_output_is_named(skill, tmp_path):
    shutil.copy(CHUNK / "papers.jsonl", tmp_path)
    assert checked(skill, tmp_path) == (1, "还没有 judged.jsonl\n")


def test_the_packaged_taste_and_instructions_pass_and_a_broken_example_or_a_reason_left_out_is_named(skill, tmp_path):
    taste, instructions = packaged_taste(), packaged_instructions(ABSTRACT)
    assert checked(skill, "--guideline", taste, instructions) == (0, "合格\n")
    text = instructions.read_text()
    example = next(line for line in text.splitlines() if line.startswith('{"id":'))
    broken = json.dumps(json.loads(example) | {"interest": "maybe"}, ensure_ascii=False)
    (tmp_path / "instructions.md").write_text(text.replace(example, broken))
    code, output = checked(skill, "--guideline", taste, tmp_path / "instructions.md")
    assert code == 1
    assert "的示例" in output
    code, output = checked(skill, "--guideline", instructions)
    assert code == 1
    assert "都没有提到原因 audience" in output


MAIN_TEXT_CHUNK = Path(__file__).parent.parent / "fixtures" / "recall" / "main-text-chunk"
MAIN_TEXT_TIERS = Path(__file__).parent.parent / "fixtures" / "recall" / "main-text-tiers"


@pytest.fixture(scope="module")
def main_text_skill(tmp_path_factory):
    kept = tmp_path_factory.mktemp("kept") / "skill"
    keep_skill(MAIN_TEXT, MAIN_TEXT, kept, packaged_taste(), packaged_instructions(MAIN_TEXT))
    return kept


def main_text_chunk_with(tmp_path, change, chunk=MAIN_TEXT_CHUNK):
    shutil.copy(chunk / "papers.jsonl", tmp_path)
    rows = [json.loads(line) for line in (chunk / "judged.jsonl").read_text().splitlines()]
    (tmp_path / "judged.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in change(rows)))
    return tmp_path


def test_the_main_text_output_of_a_real_agent_passes_and_so_do_the_packaged_taste_and_instructions(main_text_skill):
    assert checked(main_text_skill, MAIN_TEXT_CHUNK) == (0, "合格\n")
    assert checked(main_text_skill, MAIN_TEXT_TIERS) == (0, "合格\n")
    assert checked(main_text_skill, "--guideline", packaged_taste(), packaged_instructions(MAIN_TEXT)) == (0, "合格\n")


@pytest.mark.parametrize(
    ("change", "complaint"),
    [
        (lambda rows: [rows[0], rows[1] | {"answer": None}], "第 2 行（2606.05769）answer：这篇带着摘要筛选的问题，要写出答案"),
        (lambda rows: [rows[0] | {"answer": "没有交代"}, rows[1]], "第 1 行（2606.06201）answer：这篇没有摘要筛选的问题，应为 null"),
        (lambda rows: [row | {"summary": rows[0]["summary"]} for row in rows], "2 篇共用同一句 summary"),
        (
            lambda rows: [rows[0] | {"tier": "related", "reason": None}, rows[1]],
            "第 1 行（2606.06201）整行：Value error, reason 为 null 时",
        ),
        (lambda rows: [rows[0] | {"tier": "related", "reason": "unclear"}, rows[1]], None),
        (lambda rows: [rows[0] | {"directions": ["model"]}, rows[1]], "第 1 行（2606.06201）整行：Value error, reason 是 field，"),
        (lambda rows: [rows[0], rows[1] | {"directions": []}], "第 2 行（2606.05769）整行：Value error, reason 是 generality，"),
        (lambda rows: [rows[0], rows[1] | {"tier": "related", "reason": "weak_contribution"}], "第 2 行（2606.05769）reason："),
        (lambda rows: [rows[0], rows[1] | {"tier": "noted", "reason": "unclear"}], "第 2 行（2606.05769）整行：Input tag 'noted'"),
        (lambda rows: [rows[0], rows[1] | {"tier": "interested", "reason": None}], "第 2 行（2606.05769）featured_candidate："),
        (lambda rows: [rows[0], rows[1] | {"featured_candidate": False}], "第 2 行（2606.05769）featured_candidate：Extra inputs are not permitted"),
        (
            lambda rows: [rows[0], rows[1] | {"tier": "related", "reason": None, "featured_candidate": True}],
            "第 2 行（2606.05769）featured_candidate：Extra inputs are not permitted",
        ),
    ],
)
def test_each_kind_of_broken_main_text_output_is_named(main_text_skill, tmp_path, change, complaint):
    code, output = checked(main_text_skill, main_text_chunk_with(tmp_path, change))
    assert (code, output) == (0, "合格\n") if complaint is None else complaint in output


def test_an_interested_paper_that_does_not_name_the_rule_it_entered_by_is_stopped(main_text_skill, tmp_path):
    _code, output = checked(main_text_skill, main_text_chunk_with(tmp_path, lambda rows: [rows[0], rows[1] | {"reason": None}, *rows[2:]], MAIN_TEXT_TIERS))
    assert "第 2 行（2612.16328）reason：" in output


CURATE_CHUNKS = Path(__file__).parent.parent / "fixtures" / "recall"


@pytest.fixture(scope="module", params=[REVIEW, PICK])
def curate_skill(request, tmp_path_factory):
    kept = tmp_path_factory.mktemp("kept") / "skill"
    keep_skill(CURATE, request.param, kept, packaged_taste(), packaged_instructions(CURATE, request.param))
    return request.param, kept


def test_the_curate_output_of_a_real_agent_passes_and_so_do_the_packaged_instructions(curate_skill):
    role, kept = curate_skill
    assert checked(kept, CURATE_CHUNKS / f"curate-{role}") == (0, "合格\n")
    assert (kept / "featured.md").read_text() == (packaged_instructions(CURATE, role).parent.parent / "featured.md").read_text()
    assert checked(kept, "--guideline", packaged_taste(), packaged_instructions(CURATE, role)) == (0, "合格\n")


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
    keep_skill(CURATE, role, kept, packaged_taste(), packaged_instructions(CURATE, role))
    chunk = tmp_path / "chunk"
    chunk.mkdir()
    shutil.copy(CURATE_CHUNKS / f"curate-{role}" / "papers.jsonl", chunk)
    rows = [json.loads(line) for line in (CURATE_CHUNKS / f"curate-{role}" / "judged.jsonl").read_text().splitlines()]
    (chunk / "judged.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in change(rows)))
    code, output = checked(kept, chunk)
    assert code == 1
    assert complaint in output
