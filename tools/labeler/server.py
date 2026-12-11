import argparse
import json
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from common import PAGE_PATH, RECALL_PATH

INTERESTS = {"want": "想看", "unsure": "待定", "no": "不想看"}
REASONS = {"unrelated": "不相关", "narrow": "不够通用", "weak": "贡献弱"}
UNSURE_REASONS = {
    "conflict": "两条规则冲突",
    "uncovered": "没有方向能装下",
    "target": "看不出对象是否在范围内",
    "impact": "看不出有没有启示",
    "generality": "看不出是否通用",
    "substance": "看不出有没有实质",
}
REVIEW_ORDER = [*UNSURE_REASONS, "want", "weak", "narrow", "unrelated"]
MODEL_FIELDS = ("interest", "reason", "direction", "summary_draft", "why")
MAX_NOTE_CHARS = 2000
MAX_REQUEST_BYTES = 65536


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def latest_day() -> str:
    days = sorted(path.name for path in RECALL_PATH.glob("[0-9]*") if (path / "papers.jsonl").exists())
    if not days:
        raise SystemExit(f"{RECALL_PATH} 里没有任何一天的论文")
    return days[-1]


def latest_round(day_dir: Path) -> Path:
    finished = [path for path in day_dir.glob("round_*") if (path / "recall.jsonl").exists()]
    if not finished:
        raise SystemExit(f"{day_dir} 里没有跑完的 round")
    return max(finished, key=lambda path: int(path.name.split("_")[1]))


def labels_file(day_dir: Path) -> Path:
    return day_dir / "labels.jsonl"


def papers_with_model_judgment(day_dir: Path) -> tuple[str, list[dict]]:
    round_dir = latest_round(day_dir)
    judged = {row["id"]: row for row in read_jsonl(round_dir / "recall.jsonl")}
    papers = [paper | {"model": {field: judged[paper["id"]][field] for field in MODEL_FIELDS}} for paper in read_jsonl(day_dir / "papers.jsonl")]
    papers.sort(key=lambda paper: REVIEW_ORDER.index(paper["model"]["reason"] or paper["model"]["interest"]))
    return f"{day_dir.name}/{round_dir.name}", papers


def validate(raw: dict, known_ids: set[str]) -> dict:
    paper_id, interest, reason, note = raw.get("id"), raw.get("interest"), raw.get("reason"), raw.get("note") or ""
    if paper_id not in known_ids:
        raise ValueError(f"不认识的论文 id：{paper_id!r}")
    if interest is not None and interest not in INTERESTS:
        raise ValueError(f"不认识的 interest：{interest!r}")
    if not isinstance(note, str) or len(note) > MAX_NOTE_CHARS:
        raise ValueError(f"备注必须是不超过 {MAX_NOTE_CHARS} 字的字符串")
    if interest == "no" and reason not in REASONS:
        raise ValueError(f"不想看必须带原因，收到 {reason!r}")
    return {"id": paper_id, "interest": interest, "reason": reason if interest == "no" else None, "note": note.strip()}


def load_labels(path: Path) -> dict[str, dict]:
    return {row["id"]: row for row in read_jsonl(path)} if path.exists() else {}


def apply_label(labels: dict[str, dict], row: dict) -> None:
    if row["interest"] is None:
        labels.pop(row["id"], None)
    else:
        labels[row["id"]] = row


def save_labels(path: Path, labels: dict[str, dict], paper_order: list[str]) -> None:
    lines = [json.dumps(labels[paper_id], ensure_ascii=False) + "\n" for paper_id in paper_order if paper_id in labels]
    scratch = path.with_suffix(".jsonl.writing")
    scratch.write_text("".join(lines))
    scratch.replace(path)


def page_state(name: str, papers: list[dict], labels: dict[str, dict]) -> dict:
    return {"name": name, "interests": INTERESTS, "reasons": REASONS, "unsureReasons": UNSURE_REASONS, "papers": papers, "labels": labels}


def to_json_bytes(value) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode()


def make_handler(name: str, papers: list[dict], label_file: Path):
    paper_order = [paper["id"] for paper in papers]
    known_ids = set(paper_order)

    class Handler(BaseHTTPRequestHandler):
        def reply(self, status: int, body: bytes, content_type: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/":
                self.reply(200, PAGE_PATH.read_bytes(), "text/html")
            elif self.path == "/api/state":
                self.reply(200, to_json_bytes(page_state(name, papers, load_labels(label_file))))
            else:
                self.reply(404, b"{}")

        def do_POST(self) -> None:
            cross_site_pages_cannot_send_this = self.headers.get("Content-Type") == "application/json"
            if self.path != "/api/label" or not cross_site_pages_cannot_send_this:
                return self.reply(404, b"{}")
            try:
                size = int(self.headers.get("Content-Length", 0))
                if size > MAX_REQUEST_BYTES:
                    raise ValueError("请求太大")
                row = validate(json.loads(self.rfile.read(size)), known_ids)
            except (ValueError, AttributeError) as e:
                return self.reply(400, to_json_bytes({"error": str(e)}))
            row["at"] = datetime.now(UTC).isoformat(timespec="seconds")
            labels = load_labels(label_file)
            apply_label(labels, row)
            save_labels(label_file, labels, paper_order)
            self.reply(200, to_json_bytes(row))

        def log_message(self, *args) -> None:
            pass

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description="本地验收页面：读 data/daily/<日期> 最新一轮的模型判断，人工结论写到同一天的 labels.jsonl，每篇一行")
    ap.add_argument("--day", help="yyyymmdd，默认取 data/daily 里最新的一天")
    ap.add_argument("--port", type=int, default=8642)
    args = ap.parse_args()

    day_dir = RECALL_PATH / (args.day or latest_day())
    name, papers = papers_with_model_judgment(day_dir)
    label_file = labels_file(day_dir)
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(name, papers, label_file))
    print(f"{name}：{len(papers)} 篇，已验收 {len(load_labels(label_file))} 篇", flush=True)
    print(f"http://127.0.0.1:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
