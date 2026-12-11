from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
PAGE_PATH = Path(__file__).with_name("index.html")
RECALL_PATH = ROOT / "data/recall"
