import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path

SETS = Path(__file__).resolve().parent
ROOT = SETS.parent.parent
RECALL = ROOT / ".claude/skills/papers-recall/recall.py"
RUNS = ROOT / "data/evals/recall"
BASELINES = SETS / "baselines"
README = SETS / "README.md"
RESULTS_HEADING = "## Baseline 结果"
METRICS = ("wrongly_dropped", "wrongly_passed", "interest_match", "reason_match", "direction_overlap", "cannot_judge")
JUDGED_FIELDS = ("interest", "reason", "directions", "why")
ENTERS_RANKING = {"want", "unsure", "cannot_judge"}


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def set_path(name):
    path = SETS / f"{name}.jsonl"
    if not path.exists():
        sys.exit(f"没有测试集 {name}：{path}")
    return path


def prepare(name, model, chunk_size):
    command = ["uv", "run", "--with", "pydantic", str(RECALL), "prepare-file", str(set_path(name)), str(RUNS / name), "--model", model, "--chunk-size", str(chunk_size)]
    sys.exit(subprocess.run(command).returncode)


def latest_run(name):
    runs = sorted(path for path in (RUNS / name).glob("*") if (path / "run.json").exists())
    if not runs:
        sys.exit(f"测试集 {name} 还没有运行过：先执行 prepare")
    return runs[-1]


def judged_rows(run):
    rows = {}
    for path in sorted(run.glob("chunk_*/judged.jsonl")):
        rows.update((row["id"], row) for row in read_jsonl(path))
    return rows


def rate(hits, total):
    return {"hits": hits, "total": total, "rate": round(hits / total, 3) if total else None}


def overlap(expected, got):
    union = set(expected) | set(got)
    return len(set(expected) & set(got)) / len(union) if union else 1.0


def mismatch(case, got):
    expected = case["expected"]
    if got is None:
        return "缺少判断"
    if got["interest"] != expected["interest"]:
        return "判断不同"
    if expected["reason"] is not None and got["reason"] != expected["reason"]:
        return "原因不同"
    return None


def evaluate(cases, judged):
    pairs = [(case, judged.get(case["id"])) for case in cases]
    answered = [(case, got) for case, got in pairs if got is not None]
    should_enter = [(case, got) for case, got in answered if case["expected"]["interest"] in ENTERS_RANKING]
    should_drop = [(case, got) for case, got in answered if case["expected"]["interest"] not in ENTERS_RANKING]
    same_interest = [(case, got) for case, got in answered if got["interest"] == case["expected"]["interest"]]
    reason_checked = [(case, got) for case, got in same_interest if case["expected"]["reason"] is not None]
    direction_checked = [
        (case, got) for case, got in same_interest if got["interest"] == "want" and case["expected"]["directions"] is not None
    ]
    return {
        "cases": len(cases),
        "missing": len(pairs) - len(answered),
        "wrongly_dropped": rate(sum(got["interest"] not in ENTERS_RANKING for _, got in should_enter), len(should_enter)),
        "wrongly_passed": rate(sum(got["interest"] in ENTERS_RANKING for _, got in should_drop), len(should_drop)),
        "interest_match": rate(len(same_interest), len(answered)),
        "reason_match": rate(sum(got["reason"] == case["expected"]["reason"] for case, got in reason_checked), len(reason_checked)),
        "direction_overlap": round(sum(overlap(case["expected"]["directions"], got["directions"]) for case, got in direction_checked) / len(direction_checked), 3)
        if direction_checked
        else None,
        "cannot_judge": sum(got["interest"] == "cannot_judge" for _, got in answered),
        "mismatches": [
            {
                "id": case["id"],
                "title": case["title"],
                "problem": problem,
                "expected": case["expected"],
                "got": None if got is None else {field: got[field] for field in JUDGED_FIELDS},
                "basis": case["basis"],
            }
            for case, got in pairs
            if (problem := mismatch(case, got))
        ],
    }


def find_run(name, run):
    return RUNS / name / run if run else latest_run(name)


def run_model(run):
    return json.loads((run / "run.json").read_text())["model"]


def guideline_digest(run):
    return hashlib.sha256((run / "guideline.md").read_bytes()).hexdigest()[:12]


def baseline_path(name, model):
    return BASELINES / name / f"{model}.json"


def headline(result):
    return {metric: value["rate"] if isinstance(value, dict) else value for metric, value in result.items() if metric in METRICS}


def compare(baseline, result, judged):
    before = {row["id"]: row for row in baseline["judged"]}
    return {
        "baseline_run": baseline["run"],
        "same_guideline": baseline["guideline"] == result["guideline"],
        "metrics": {metric: {"baseline": baseline["metrics"][metric], "now": value} for metric, value in headline(result).items()},
        "changed": [
            {"id": paper, "baseline": before[paper]["interest"], "now": row["interest"], "why": row["why"]}
            for paper, row in judged.items()
            if paper in before and before[paper]["interest"] != row["interest"]
        ],
    }


def report(name, run):
    run = find_run(name, run)
    judged = judged_rows(run)
    model = run_model(run)
    result = {"set": name, "run": run.name, "model": model, "guideline": guideline_digest(run), **evaluate(read_jsonl(set_path(name)), judged)}
    if baseline_path(name, model).exists() and json.loads(baseline_path(name, model).read_text())["run"] != run.name:
        result["versus_baseline"] = compare(json.loads(baseline_path(name, model).read_text()), result, judged)
    (run / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=1))


def baseline(name, run):
    run = find_run(name, run)
    judged = judged_rows(run)
    result = evaluate(read_jsonl(set_path(name)), judged)
    model = run_model(run)
    record = {
        "run": run.name,
        "guideline": guideline_digest(run),
        "metrics": headline(result),
        "judged": [{"id": paper, **{field: row[field] for field in JUDGED_FIELDS}} for paper, row in judged.items()],
    }
    path = baseline_path(name, model)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    write_results_table()
    print(path.relative_to(ROOT))


def percent(value):
    return "—" if value is None else f"{value:.1%}"


def write_results_table():
    lines = [
        RESULTS_HEADING,
        "",
        "由 `baseline` 命令生成，不要手改。",
        "",
        "| 测试集 | 模型 | 运行 | guideline | 漏放 | 错放 | 判断一致 | 原因一致 | 方向重合 | 无法判断 |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for path in sorted(BASELINES.glob("*/*.json")):
        record = json.loads(path.read_text())
        metrics = record["metrics"]
        rates = [percent(metrics[metric]) for metric in METRICS[:-1]]
        lines.append(f"| {path.parent.name} | {path.stem} | {record['run']} | {record['guideline']} | {' | '.join(rates)} | {metrics['cannot_judge']} |")
    text = README.read_text()
    head = text.split(RESULTS_HEADING)[0].rstrip("\n")
    README.write_text(head + "\n\n" + "\n".join(lines) + "\n")


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    preparing = commands.add_parser("prepare")
    preparing.add_argument("name")
    preparing.add_argument("--model", choices=("sonnet", "opus", "haiku"), default="sonnet")
    preparing.add_argument("--chunk-size", type=int, default=100)
    reporting = commands.add_parser("report")
    reporting.add_argument("name")
    reporting.add_argument("--run")
    baselining = commands.add_parser("baseline")
    baselining.add_argument("name")
    baselining.add_argument("--run")
    args = vars(parser.parse_args())
    {"prepare": prepare, "report": report, "baseline": baseline}[args.pop("command")](**args)


if __name__ == "__main__":
    main()
