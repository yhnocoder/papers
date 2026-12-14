import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, time, timedelta, timezone
from itertools import zip_longest
from pathlib import Path
from zoneinfo import ZoneInfo

from pydantic import ValidationError
from schema import JUDGMENT, REASONS

SKILL = Path(__file__).resolve().parent
ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=SKILL, text=True).strip())
CATALOG = ROOT / "data/catalog"
WORK = ROOT / "data/recall/work"
RUNS = ROOT / "data/recall/runs"
GUIDELINE = SKILL / "guideline.md"
SCHEMA = SKILL / "schema.py"
CHECK = f"uv run --with pydantic {SKILL / 'recall.py'} check"
CUTOFF = time(14, 0, tzinfo=ZoneInfo("America/New_York"))
CHUNK_SIZE = 100
PAGE_SIZE = 20
PAPER_FIELDS = ("id", "title", "authors", "cats", "comments", "abstract")
MODELS = ("sonnet", "opus", "haiku")
ENTERS_RANKING = ("want", "unsure", "cannot_judge")
MAX_PAPERS_SHARING_A_DRAFT = 10


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write_jsonl(path, rows):
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n")


def now():
    return datetime.now(timezone.utc)


def batch_window(date):
    day = datetime.strptime(date, "%Y%m%d").date()
    if day.weekday() >= 5:
        sys.exit(f"{date} 是周末，不是批次")
    previous = day - timedelta(days=1)
    while previous.weekday() >= 5:
        previous -= timedelta(days=1)
    return datetime.combine(previous, CUTOFF), datetime.combine(day, CUTOFF)


def fetch(date):
    output = WORK / date / "papers.jsonl"
    if output.exists():
        return read_jsonl(output)
    start, end = batch_window(date)
    iso_day = datetime.strptime(date, "%Y%m%d").date().isoformat()
    output.parent.mkdir(parents=True, exist_ok=True)
    query = f"""
        copy (
            select id, title, authors, cats, comments, abstract
            from read_parquet('{CATALOG}/**/*.parquet')
            where version = 1
              and submitted >= timestamptz '{start.isoformat()}'
              and submitted < timestamptz '{end.isoformat()}'
            qualify row_number() over (partition by id order by id) = 1
            order by md5(id || '{iso_day}')
        ) to '{output}' (format json)
    """
    subprocess.run(["duckdb", "-no-agent", "-c", query], check=True, capture_output=True)
    papers = read_jsonl(output)
    if not papers:
        output.unlink()
        sys.exit(f"{date} 的批次窗口里没有论文：检查 data/catalog 是否同步到了这一天")
    return papers


def guideline_examples():
    return [json.loads(line) for line in GUIDELINE.read_text().splitlines() if line.startswith('{"id":')]


def guideline_problems():
    text = GUIDELINE.read_text()
    problems = [f"guideline.md 没有提到原因 {reason}" for reason in REASONS if f"`{reason}`" not in text]
    for example in guideline_examples():
        problems += [f"guideline.md 的示例 {example.get('id')} 不合格：{problem}" for problem in row_problems(example)]
    return problems


def chunk_dirs(workdir):
    return sorted(workdir.glob("chunk_*"), key=lambda path: int(path.name.split("_")[1]))


def workflow_args(workdir, chunks):
    run = json.loads((workdir / "run.json").read_text())
    extra = {"extra": run["extra"]} if run["extra"] else {}
    return {"workdir": str(workdir), "chunks": [str(chunk) for chunk in chunks], "model": run["model"], "check": CHECK, **extra}


def paper_text(paper):
    details = [f"作者：{paper['authors']}" if paper.get("authors") else None, f"分类：{', '.join(paper['cats'])}" if paper.get("cats") else None, f"comment：{paper['comments']}" if paper.get("comments") else None]
    return "\n\n".join([f"## {paper['id']}", f"**{paper['title']}**", *filter(None, details), paper["abstract"]])


def write_pages(pages, papers):
    pages.mkdir()
    for number, start in enumerate(range(0, len(papers), PAGE_SIZE), 1):
        (pages / f"{number:02d}.md").write_text("\n\n".join(paper_text(paper) for paper in papers[start : start + PAGE_SIZE]) + "\n")


def stage(papers, workdir, model, extra, source, chunk_size):
    if problems := guideline_problems():
        sys.exit("\n".join(problems))
    started = now()
    workdir = workdir / started.strftime("%Y%m%dT%H%M%SZ")
    workdir.mkdir(parents=True)
    shutil.copy(GUIDELINE, workdir)
    shutil.copy(SCHEMA, workdir)
    for number, start in enumerate(range(0, len(papers), chunk_size), 1):
        chunk = workdir / f"chunk_{number}"
        chunk.mkdir()
        chunk_papers = [{field: paper.get(field) for field in PAPER_FIELDS} for paper in papers[start : start + chunk_size]]
        write_jsonl(chunk / "papers.jsonl", chunk_papers)
        write_pages(chunk / "pages", chunk_papers)
    write_json(workdir / "run.json", {
        **source,
        "run": workdir.name,
        "started_at": started.isoformat(timespec="seconds"),
        "model": model,
        "extra": extra,
        "chunk_size": chunk_size,
    })
    print(json.dumps(workflow_args(workdir, chunk_dirs(workdir)), ensure_ascii=False))


def prepare(date, model, extra, chunk_size):
    stage(fetch(date), WORK / date, model, extra, {"date": date}, chunk_size)


def prepare_file(papers, workdir, model, extra, chunk_size):
    stage(read_jsonl(papers), Path(workdir).resolve(), model, extra, {"papers": str(Path(papers).resolve())}, chunk_size)


def row_problems(row):
    try:
        JUDGMENT.validate_python(row)
    except ValidationError as error:
        return [f"{'.'.join(str(part) for part in problem['loc'][1:]) or '整行'}：{problem['msg']}" for problem in error.errors()]
    return []


def id_problems(expected, written):
    counts = Counter(written)
    missing = [identity for identity in expected if identity not in counts]
    unexpected = [identity for identity in counts if identity is not None and identity not in expected]
    repeated = [identity for identity in counts if identity in expected and counts[identity] > 1]
    problems = [
        f"{label}：{'、'.join(ids)}"
        for label, ids in (("缺少这些论文", missing), ("papers.jsonl 里没有这些 id", unexpected), ("这些 id 写了不止一行", repeated))
        if ids
    ]
    if not problems and written != expected:
        line = next(number for number, (left, right) in enumerate(zip_longest(written, expected, fillvalue=object()), 1) if left != right)
        problems.append(f"顺序和 papers.jsonl 不一致，从第 {line} 行（{written[line - 1]}）开始")
    return problems


def chunk_problems(chunk):
    papers, judged_path = read_jsonl(chunk / "papers.jsonl"), chunk / "judged.jsonl"
    if not judged_path.exists():
        return ["还没有 judged.jsonl"]
    try:
        judged = read_jsonl(judged_path)
    except json.JSONDecodeError as error:
        return [f"judged.jsonl 不是合法的 JSONL：{error}"]
    problems = id_problems([paper["id"] for paper in papers], [row.get("id") if isinstance(row, dict) else None for row in judged])
    for number, row in enumerate(judged, 1):
        identity = row.get("id") if isinstance(row, dict) else None
        problems += [f"第 {number} 行（{identity}）{problem}" for problem in row_problems(row)]
    drafts = Counter(row["summary_draft"].strip() for row in judged if isinstance(row, dict) and isinstance(row.get("summary_draft"), str))
    draft, sharing = drafts.most_common(1)[0] if drafts else ("", 0)
    if sharing > MAX_PAPERS_SHARING_A_DRAFT:
        problems.append(f"{sharing} 篇共用同一句 summary_draft，没有逐篇写：{draft[:40]}")
    return problems


def check(chunk):
    if problems := chunk_problems(Path(chunk)):
        sys.exit("\n".join(problems))
    print("合格")


def finish(workdir):
    workdir = Path(workdir).resolve()
    run = json.loads((workdir / "run.json").read_text())
    if "date" not in run:
        sys.exit(f"{workdir} 不是 prepare 按日期准备的运行，没有对应的记录位置")
    date = run["date"]
    chunks = chunk_dirs(workdir)
    failed = {chunk: problems for chunk in chunks if (problems := chunk_problems(chunk))}
    if failed:
        report = {**workflow_args(workdir, failed), "problems": {chunk.name: problems[:5] for chunk, problems in failed.items()}}
        sys.exit(json.dumps(report, ensure_ascii=False, indent=1))
    judgments = [
        {"chunk": number, "position": position, **JUDGMENT.validate_python(row).model_dump()}
        for number, chunk in enumerate(chunks, 1)
        for position, row in enumerate(read_jsonl(chunk / "judged.jsonl"), 1)
    ]
    counts = Counter(row["interest"] for row in judgments)
    record = RUNS / f"date={date}" / f"run={run['run']}"
    record.mkdir(parents=True)
    shutil.copy(workdir / "guideline.md", record)
    write_jsonl(record / "judgments.jsonl", judgments)
    write_json(record / "run.json", {
        **run,
        "finished_at": now().isoformat(timespec="seconds"),
        "guideline_sha256": hashlib.sha256((workdir / "guideline.md").read_bytes()).hexdigest(),
        "papers": len(judgments),
        "counts": dict(counts),
    })
    entering = sum(counts[interest] for interest in ENTERS_RANKING)
    print(json.dumps({
        "record": str(record),
        "papers": len(judgments),
        "enters_ranking": entering,
        "enters_ranking_rate": round(entering / len(judgments), 3),
        "counts": dict(counts),
        "want_by_direction": dict(Counter(direction for row in judgments if row["interest"] == "want" for direction in row["directions"]).most_common()),
        "unsure_by_reason": dict(Counter(row["reason"] for row in judgments if row["interest"] == "unsure").most_common()),
        "no_by_reason": dict(Counter(row["reason"] for row in judgments if row["interest"] == "no").most_common()),
        "cannot_judge": [{field: row[field] for field in ("id", "reason", "why")} for row in judgments if row["interest"] == "cannot_judge"],
    }, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    preparing = commands.add_parser("prepare")
    preparing.add_argument("date")
    preparing.add_argument("--model", choices=MODELS, default="sonnet")
    preparing.add_argument("--extra")
    preparing.add_argument("--chunk-size", type=int, default=CHUNK_SIZE)
    preparing_file = commands.add_parser("prepare-file")
    preparing_file.add_argument("papers")
    preparing_file.add_argument("workdir")
    preparing_file.add_argument("--model", choices=MODELS, default="sonnet")
    preparing_file.add_argument("--extra")
    preparing_file.add_argument("--chunk-size", type=int, default=CHUNK_SIZE)
    commands.add_parser("check").add_argument("chunk")
    commands.add_parser("finish").add_argument("workdir")
    args = vars(parser.parse_args())
    {"prepare": prepare, "prepare-file": prepare_file, "check": check, "finish": finish}[args.pop("command")](**args)


if __name__ == "__main__":
    main()
