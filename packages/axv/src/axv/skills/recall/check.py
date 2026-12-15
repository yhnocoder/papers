import json
import sys
from collections import Counter
from itertools import zip_longest
from pathlib import Path

from schema import REASONS, field_of, row_problems

PAPERS = "papers.jsonl"
JUDGED = "judged.jsonl"
PASSED = "合格"
MAX_PAPERS_SHARING_A_DRAFT = 10
EXAMPLE_START = '{"id":'


def read_jsonl(path: Path) -> list[object]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def identity_of(row: object) -> object:
    return field_of(row, "id")


def id_problems(expected: list[object], written: list[object]) -> list[str]:
    counts = Counter(written)
    missing = [str(identity) for identity in expected if identity not in counts]
    unexpected = [str(identity) for identity in counts if identity is not None and identity not in expected]
    repeated = [str(identity) for identity in counts if identity in expected and counts[identity] > 1]
    problems = [
        f"{label}：{'、'.join(ids)}"
        for label, ids in (("缺少这些论文", missing), ("papers.jsonl 里没有这些 id", unexpected), ("这些 id 写了不止一行", repeated))
        if ids
    ]
    if not problems and written != expected:
        line = next(number for number, (left, right) in enumerate(zip_longest(written, expected, fillvalue=object()), 1) if left != right)
        problems.append(f"顺序和 papers.jsonl 不一致，从第 {line} 行（{written[line - 1]}）开始")
    return problems


def shared_draft_problems(judged: list[object]) -> list[str]:
    drafts = Counter(draft.strip() for row in judged if isinstance(draft := field_of(row, "summary_draft"), str))
    if not drafts:
        return []
    draft, sharing = drafts.most_common(1)[0]
    return [f"{sharing} 篇共用同一句 summary_draft，没有逐篇写：{draft[:40]}"] if sharing > MAX_PAPERS_SHARING_A_DRAFT else []


def chunk_problems(folder: Path) -> list[str]:
    papers, judged_path = read_jsonl(folder / PAPERS), folder / JUDGED
    if not judged_path.exists():
        return [f"还没有 {JUDGED}"]
    try:
        judged = read_jsonl(judged_path)
    except json.JSONDecodeError as error:
        return [f"{JUDGED} 不是合法的 JSONL：{error}"]
    problems = id_problems([identity_of(paper) for paper in papers], [identity_of(row) for row in judged])
    for number, row in enumerate(judged, 1):
        problems += [f"第 {number} 行（{identity_of(row)}）{problem}" for problem in row_problems(row)]
    return problems + shared_draft_problems(judged)


def guideline_problems(guideline: Path) -> list[str]:
    text = guideline.read_text(encoding="utf-8")
    problems = [f"{guideline} 没有提到原因 {reason}" for reason in REASONS if f"`{reason}`" not in text]
    for line in text.splitlines():
        if line.startswith(EXAMPLE_START):
            example = json.loads(line)
            problems += [f"{guideline} 的示例 {field_of(example, 'id')} 不合格：{problem}" for problem in row_problems(example)]
    return problems


def main() -> None:
    match sys.argv[1:]:
        case ["--guideline", path]:
            problems = guideline_problems(Path(path))
        case [folder] if not folder.startswith("-"):
            problems = chunk_problems(Path(folder))
        case []:
            problems = chunk_problems(Path.cwd())
        case _:
            sys.exit("用法：python3 check.py [目录] 或 python3 check.py --guideline <文件>")
    if problems:
        sys.exit("\n".join(problems))
    sys.stdout.write(PASSED + "\n")


if __name__ == "__main__":
    main()
