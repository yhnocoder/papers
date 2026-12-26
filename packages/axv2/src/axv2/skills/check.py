import json
import sys
from collections import Counter
from importlib import import_module
from pathlib import Path

from pydantic import ValidationError

schema = import_module(".schema", __package__)


def problems(row: dict, question: str | None = None, *, example: bool = False) -> list[str]:
    try:
        result = schema.JUDGMENT.validate_python(row)
    except ValidationError as error:
        return [f"{'.'.join(map(str, issue['loc']))}：{issue['msg']}" for issue in error.errors()]
    if not example and hasattr(result, "answer"):
        if question and result.answer is None:
            return [f"answer：需要回答摘要筛选留下的问题「{question}」"]
        if not question and result.answer is not None:
            return ["answer：这篇没有摘要筛选的问题，应为 null"]
    return []


def guidelines() -> list[str]:
    text = "\n".join(
        (Path(__file__).parent / name).read_text(encoding="utf-8") for name in ("taste.md", "instructions.md")
    )
    errors = [f"没有提到原因 {reason}" for reason in schema.REASONS if f"`{reason}`" not in text]
    for line in text.splitlines():
        if line.startswith('{"id":'):
            errors.extend(problems(json.loads(line), example=True))
    return errors


def read(name: str) -> list[dict]:
    rows = []
    for i, line in enumerate(Path(name).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError as error:
            sys.exit(f"{name} 第 {i} 行不是合法 JSON：{error}")
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            sys.exit(f"{name} 第 {i} 行需要一个带 id 的对象")
        rows.append(row)
    return rows


def check() -> list[str]:
    papers = {p["id"]: p.get("question") for p in read("papers.jsonl")}
    if not Path("judged.jsonl").is_file():
        return ["还没有 judged.jsonl"]
    rows = read("judged.jsonl")
    ids = [r["id"] for r in rows]
    counts = Counter(ids)
    errors = []
    for label, names in (
        ("缺少这些论文", [i for i in papers if i not in counts]),
        ("没有这些论文", [i for i in counts if i not in papers]),
        ("重复", [i for i, n in counts.items() if n > 1]),
    ):
        if names:
            errors.append(f"{label}：{'、'.join(names)}")
    if not errors and ids != list(papers):
        errors.append("顺序和 papers.jsonl 不一致")
    for i, row in enumerate(rows, 1):
        errors.extend(f"第 {i} 行（{row['id']}）{problem}" for problem in problems(row, papers.get(row["id"])))
    summaries = Counter(row["summary"].strip() for row in rows if isinstance(row.get("summary"), str))
    errors.extend(f"{n} 篇共用同一句 summary：{s[:40]}" for s, n in summaries.items() if n > schema.SUMMARY_LIMIT)
    return errors


if __name__ == "__main__":
    if errors := guidelines() if sys.argv[1:] == ["--guideline"] else check():
        sys.exit("\n".join(errors))
    print("合格")
