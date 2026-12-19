import json
import sys
from pathlib import Path

from support.fakes.planned import called, planned_answer, written

chunk = Path(sys.argv[sys.argv.index("--cwd") + 1])
step = chunk.parent.parent.name
called({"step": step, "chunk": chunk.name, "argv": sys.argv[1:], "files": sorted(str(path.relative_to(chunk)) for path in chunk.rglob("*") if path.is_file())})
answer = planned_answer(f"{step}/{chunk.name}", f"to judge {step}/{chunk.name}")
written(chunk, answer.get("files", {}))
if "judged" in answer:
    (chunk / "judged.jsonl").write_text(answer["judged"])
sys.stderr.write(answer.get("stderr", ""))
sys.stdout.write(json.dumps(answer.get("end", {"type": "end", "status": "finished"})) + "\n")
sys.exit(answer.get("exit", 0))
