import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from common import PAGE_PATH, RECALL_PATH, ROOT
from server import (
    apply_label,
    labels_file,
    latest_day,
    load_labels,
    page_state,
    papers_with_model_judgment,
    save_labels,
    validate,
)

SERVER_BACKED_ROOT_TAG = '<html lang="zh-CN">'
BROWSER_BACKED_ROOT_TAG = '<html lang="zh-CN" data-storage="browser">'
DEFAULT_OUT_DIR = ROOT / "dist/labeler"


def build(day_dir: Path, out_dir: Path) -> None:
    page = PAGE_PATH.read_text()
    if page.count(SERVER_BACKED_ROOT_TAG) != 1:
        raise SystemExit(f"{PAGE_PATH.name} 里找不到唯一的 {SERVER_BACKED_ROOT_TAG}")
    name, papers = papers_with_model_judgment(day_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "index.html").write_text(page.replace(SERVER_BACKED_ROOT_TAG, BROWSER_BACKED_ROOT_TAG))
    (out_dir / "state.json").write_text(json.dumps(page_state(name, papers, {}), ensure_ascii=False))


def timestamp_of(row: dict) -> datetime:
    at = datetime.fromisoformat(row["at"])
    if at.tzinfo is None:
        raise ValueError(f"时间戳缺少时区：{row['at']!r}")
    return at


def merge_exported(exported: str, label_file: Path, paper_order: list[str]) -> int:
    known_ids = set(paper_order)
    incoming = []
    for line in filter(str.strip, exported.splitlines()):
        raw = json.loads(line)
        incoming.append(validate(raw, known_ids) | {"at": raw["at"]})
    labels = load_labels(label_file)
    changed = 0
    for row in sorted(incoming, key=timestamp_of):
        current = labels.get(row["id"])
        if current is None or timestamp_of(row) > timestamp_of(current):
            apply_label(labels, row)
            changed += 1
    save_labels(label_file, labels, paper_order)
    return changed


def main() -> None:
    ap = argparse.ArgumentParser(description="验收页面的静态版本：结论存在浏览器里，导出后合并回 data/daily/<日期>/labels.jsonl")
    ap.add_argument("--day", help="yyyymmdd，默认取 data/daily 里最新的一天")
    commands = ap.add_subparsers(dest="command", required=True)
    build_command = commands.add_parser("build", help="生成可以直接拖到静态托管上的目录")
    build_command.add_argument("--out", type=Path, default=DEFAULT_OUT_DIR)
    import_command = commands.add_parser("import", help="把页面导出的结论合并进 labels.jsonl")
    import_command.add_argument("exported", help="导出的文件路径，或用 - 从标准输入读")
    args = ap.parse_args()

    day_dir = RECALL_PATH / (args.day or latest_day())
    if args.command == "build":
        build(day_dir, args.out)
        print(f"已生成 {args.out}，把这个目录拖到静态托管上即可")
    else:
        exported = sys.stdin.read() if args.exported == "-" else Path(args.exported).read_text()
        paper_order = [paper["id"] for paper in papers_with_model_judgment(day_dir)[1]]
        changed = merge_exported(exported, labels_file(day_dir), paper_order)
        print(f"更新 {changed} 篇，写入 {labels_file(day_dir)}")


if __name__ == "__main__":
    main()
