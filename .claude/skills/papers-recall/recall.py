import argparse
import json
import shutil
import subprocess
import sys
from collections import Counter
from datetime import datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SKILL = Path(__file__).resolve().parent
ROOT = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], cwd=SKILL, text=True).strip())
CATALOG = ROOT / "data/catalog"
DAILY = ROOT / "data/recall"
STANDARD = SKILL / "guideline.md"
CUTOFF = time(14, 0, tzinfo=ZoneInfo("America/New_York"))
CHUNK_SIZE = 135
PAPER_FIELDS = ("id", "title", "authors", "cats", "comments", "abstract")
MODELS = ("sonnet", "opus", "haiku")
RESULT_FIELDS = ("id", "interest", "reason", "direction", "summary_draft", "why")
NEEDS_THE_READER = ("conflict", "uncovered")
NEEDS_THE_FULL_TEXT = ("target", "impact", "generality", "substance")
REASONS_BY_INTEREST = {"want": (None,), "unsure": NEEDS_THE_READER + NEEDS_THE_FULL_TEXT, "no": ("unrelated", "narrow", "weak")}
REASON_NAMES = {
    "unrelated": "不相关",
    "narrow": "不够通用",
    "weak": "贡献弱",
    "conflict": "两条规则冲突",
    "uncovered": "没有方向能装下",
    "target": "看不出对象是否在范围内",
    "impact": "看不出有没有启示",
    "generality": "看不出是否通用",
    "substance": "看不出有没有实质",
}
DIRECTIONS = (None, "模型", "效率", "行为与评测", "Agent", "生成", "检索与推荐", "旁支")
MAX_PAPERS_SHARING_A_DRAFT = 10


def read_jsonl(path):
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def write_jsonl(path, rows):
    Path(path).write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def batch_window(date):
    day = datetime.strptime(date, "%Y%m%d").date()
    if day.weekday() >= 5:
        sys.exit(f"{date} 是周末，不是批次")
    previous = day - timedelta(days=1)
    while previous.weekday() >= 5:
        previous -= timedelta(days=1)
    return datetime.combine(previous, CUTOFF), datetime.combine(day, CUTOFF)


def fetch(date):
    output = DAILY / date / "papers.jsonl"
    if output.exists():
        print(json.dumps({"papers": len(read_jsonl(output)), "file": str(output), "reused": True}, ensure_ascii=False))
        return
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
    print(json.dumps({"papers": len(papers), "file": str(output), "window": [start.isoformat(), end.isoformat()]}, ensure_ascii=False))


def rounds(date):
    numbers = [int(path.name.split("_")[1]) for path in (DAILY / date).glob("round_*") if path.is_dir()]
    return sorted(numbers)


def latest_round(date):
    if not rounds(date):
        sys.exit(f"{date} 还没有准备过：先执行 prepare")
    return DAILY / date / f"round_{rounds(date)[-1]}"


def split_options(options):
    if options and options[0] in MODELS:
        return options[0], " ".join(options[1:])
    return "sonnet", " ".join(options)


def prepare(date, options):
    model, extra = split_options(options)
    workdir = DAILY / date / f"round_{(rounds(date) or [0])[-1] + 1}"
    workdir.mkdir(parents=True)
    shutil.copy(STANDARD, workdir / "guideline.md")
    papers = [{field: paper.get(field) for field in PAPER_FIELDS} for paper in read_jsonl(DAILY / date / "papers.jsonl")]
    chunks = [papers[start : start + CHUNK_SIZE] for start in range(0, len(papers), CHUNK_SIZE)]
    for number, chunk in enumerate(chunks, 1):
        write_jsonl(workdir / f"papers_{number}.jsonl", chunk)
    run = {"model": model, **({"extra": extra} if extra else {})}
    (workdir / "run.json").write_text(json.dumps(run, ensure_ascii=False))
    print(json.dumps({"workdir": str(workdir), "chunks": len(chunks), **run}, ensure_ascii=False))


def row_problems(row):
    interest, reason = row.get("interest"), row.get("reason")
    if interest not in REASONS_BY_INTEREST:
        return [f"interest 取值非法 {interest!r}"]
    problems = []
    if reason not in REASONS_BY_INTEREST[interest]:
        problems.append(f"{interest} 不能配 reason {reason!r}")
    if row.get("direction") not in DIRECTIONS:
        problems.append(f"direction 取值非法 {row.get('direction')!r}")
    for field in ("summary_draft", "why"):
        if not isinstance(row.get(field), str) or not row[field].strip():
            problems.append(f"没有写 {field}")
    return problems


def chunk_problems(papers, judged):
    problems = []
    if [row.get("id") for row in judged] != [paper["id"] for paper in papers]:
        problems.append("id 和输入不一致（数量、顺序或重复）")
    problems += [f"{row.get('id')}: {problem}" for row in judged for problem in row_problems(row)]
    drafts = Counter(row["summary_draft"].strip() for row in judged if isinstance(row.get("summary_draft"), str))
    draft, sharing = drafts.most_common(1)[0] if drafts else ("", 0)
    if sharing > MAX_PAPERS_SHARING_A_DRAFT:
        problems.append(f"{sharing} 篇共用同一句 summary_draft，没有逐篇写：{draft[:40]}")
    return problems


def merge(date):
    workdir = latest_round(date)
    paper_files = sorted(workdir.glob("papers_*.jsonl"), key=lambda path: int(path.stem.split("_")[1]))
    merged, failed = [], {}
    for papers_path in paper_files:
        judged_path = papers_path.with_name(papers_path.name.replace("papers", "judged"))
        problems = ["缺少输出文件"] if not judged_path.exists() else chunk_problems(read_jsonl(papers_path), read_jsonl(judged_path))
        if problems:
            failed[judged_path.name] = problems[:5]
        else:
            merged += read_jsonl(judged_path)
    if failed:
        sys.exit(json.dumps(failed, ensure_ascii=False, indent=1))
    output = workdir / "recall.jsonl"
    write_jsonl(output, [{field: row.get(field) for field in RESULT_FIELDS} for row in merged])
    print(output)


def paper_line(row, titles):
    return f"- [{titles[row['id']]}](https://arxiv.org/abs/{row['id']}) {row['summary_draft'].rstrip('。')}。{row['why'].rstrip('。')}。"


def section(heading, rows, titles):
    return [f"{heading}（{len(rows)}）", "", *(paper_line(row, titles) for row in rows), ""] if rows else []


def by_direction(rows):
    return sorted(rows, key=lambda row: DIRECTIONS.index(row["direction"]))


def reading_list(date, run, judged, titles):
    with_reason = lambda reason: [row for row in judged if row["reason"] == reason]
    wanted = [row for row in judged if row["interest"] == "want"]
    unsure = [row for row in judged if row["interest"] == "unsure"]
    lines = [
        f"# {date} 摘要阶段",
        "",
        f"共 {len(judged)} 篇，放行 {len(wanted) + len(unsure)} 篇：想看 {len(wanted)}，待定 {len(unsure)}。模型：{run['model']}。",
        "",
        *([f"这一次的额外要求：{run['extra']}", ""] if run.get("extra") else []),
        "## 待定：等你定",
        "",
    ]
    for reason in NEEDS_THE_READER:
        lines += section(f"### {REASON_NAMES[reason]}", by_direction(with_reason(reason)), titles)
    lines += ["## 待定：等读正文", ""]
    for reason in NEEDS_THE_FULL_TEXT:
        lines += section(f"### {REASON_NAMES[reason]}", by_direction(with_reason(reason)), titles)
    for direction, _ in Counter(row["direction"] for row in wanted).most_common():
        lines += section(f"## 想看 · {direction or '未归方向'}", [row for row in wanted if row["direction"] == direction], titles)
    lines += ["## 不想看", ""]
    for reason in ("weak", "narrow", "unrelated"):
        lines += section(f"### {REASON_NAMES[reason]}", with_reason(reason), titles)
    return "\n".join(lines)


def summary(date):
    workdir = latest_round(date)
    judged = read_jsonl(workdir / "recall.jsonl")
    run = json.loads((workdir / "run.json").read_text())
    titles = {paper["id"]: " ".join(paper["title"].split()) for paper in read_jsonl(DAILY / date / "papers.jsonl")}
    output = workdir / "recall.md"
    output.write_text(reading_list(date, run, judged, titles))
    wanted = [row for row in judged if row["interest"] == "want"]
    unsure = [row for row in judged if row["interest"] == "unsure"]
    print(json.dumps({
        "papers": len(judged),
        "passed": len(wanted) + len(unsure),
        "want": len(wanted),
        "want_by_direction": dict(Counter(row["direction"] or "未归方向" for row in wanted)),
        "unsure": len(unsure),
        "unsure_by_reason": {REASON_NAMES[reason]: count for reason, count in Counter(row["reason"] for row in unsure).items()},
        "blocked": {REASON_NAMES[reason]: count for reason, count in Counter(row["reason"] for row in judged if row["interest"] == "no").items()},
        "list": str(output),
    }, ensure_ascii=False, indent=1))


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    for command, arguments in (("fetch", ("date",)), ("prepare", ("date", "options")), ("merge", ("date",)), ("summary", ("date",))):
        sub = commands.add_parser(command)
        for argument in arguments:
            sub.add_argument(argument, **({"nargs": "*"} if argument == "options" else {}))
    args = vars(parser.parse_args())
    {"fetch": fetch, "prepare": prepare, "merge": merge, "summary": summary}[args.pop("command")](**args)


if __name__ == "__main__":
    main()
