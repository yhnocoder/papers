import json
import sys
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from itertools import zip_longest
from pathlib import Path
from typing import Annotated, cast

from pydantic import StringConstraints, TypeAdapter, ValidationError

PAPERS = "papers.jsonl"
JUDGED = "judged.jsonl"
PASSED = "合格"
EXAMPLE_START = '{"id":'

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def no_problems(_paper: object, _row: object) -> list[str]:
    return []


def no_folder_problems(_folder: Path, _papers: list[object], _judged: list[object]) -> list[str]:
    return []


@dataclass(frozen=True, slots=True)
class Step:
    row_problems: Callable[[object], list[str]]
    reasons: Sequence[str]
    own_text: str
    papers_sharing_a_text: int
    paper_problems: Callable[[object, object], list[str]] = field(default=no_problems)
    folder_problems: Callable[[Path, list[object], list[object]], list[str]] = field(default=no_folder_problems)


def problems_against[T](judgment: TypeAdapter[T], row: object, *, tagged: bool = True) -> list[str]:
    try:
        judgment.validate_python(row)
    except ValidationError as error:
        skipped = 1 if tagged else 0
        return [f"{'.'.join(str(part) for part in problem['loc'][skipped:]) or '整行'}：{problem['msg']}" for problem in error.errors()]
    return []


def field_of(row: object, name: str) -> object:
    return cast("dict[str, object]", row).get(name) if isinstance(row, dict) else None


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


def shared_text_problems(step: Step, judged: list[object]) -> list[str]:
    texts = Counter(text.strip() for row in judged if isinstance(text := field_of(row, step.own_text), str))
    if not texts:
        return []
    text, sharing = texts.most_common(1)[0]
    return [f"{sharing} 篇共用同一句 {step.own_text}，没有逐篇写：{text[:40]}"] if sharing > step.papers_sharing_a_text else []


def chunk_problems(step: Step, folder: Path) -> list[str]:
    papers, judged_path = read_jsonl(folder / PAPERS), folder / JUDGED
    if not judged_path.exists():
        return [f"还没有 {JUDGED}"]
    try:
        judged = read_jsonl(judged_path)
    except json.JSONDecodeError as error:
        return [f"{JUDGED} 不是合法的 JSONL：{error}"]
    problems = id_problems([identity_of(paper) for paper in papers], [identity_of(row) for row in judged])
    by_id = {identity_of(paper): paper for paper in papers}
    for number, row in enumerate(judged, 1):
        found = step.row_problems(row) + step.paper_problems(by_id.get(identity_of(row)), row)
        problems += [f"第 {number} 行（{identity_of(row)}）{problem}" for problem in found]
    return problems + shared_text_problems(step, judged) + step.folder_problems(folder, papers, judged)


def guideline_problems(step: Step, files: Sequence[Path]) -> list[str]:
    text = "\n".join(path.read_text(encoding="utf-8") for path in files)
    named = "、".join(str(path) for path in files)
    problems = [f"{named} 都没有提到原因 {reason}" for reason in step.reasons if f"`{reason}`" not in text]
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(EXAMPLE_START):
                example = json.loads(line)
                problems += [f"{path} 的示例 {field_of(example, 'id')} 不合格：{problem}" for problem in step.row_problems(example)]
    return problems


def main(step: Step) -> None:
    match sys.argv[1:]:
        case ["--guideline", *paths] if paths:
            problems = guideline_problems(step, [Path(path) for path in paths])
        case [folder] if not folder.startswith("-"):
            problems = chunk_problems(step, Path(folder))
        case []:
            problems = chunk_problems(step, Path.cwd())
        case _:
            sys.exit("用法：python3 check.py [目录] 或 python3 check.py --guideline <文件>...")
    if problems:
        sys.exit("\n".join(problems))
    sys.stdout.write(PASSED + "\n")
