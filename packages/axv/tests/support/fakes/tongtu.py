import json
import os
import signal
import sys
import time
from pathlib import Path

from support.edits import strings_edited
from support.fakes.planned import RECORDS, called, planned_answer, written

argv = sys.argv[1:]
workdir = Path(argv[argv.index("--workdir") + 1])
called({"paper": workdir.name, "argv": argv})
held = workdir / "status.json"
if argv[0] == "status":
    status = json.loads((held if held.exists() else RECORDS / "untouched.json").read_text())
    sys.stdout.write(json.dumps(strings_edited(status, "WORKDIR", str(workdir))) + "\n")
    sys.exit(0)
answer = planned_answer(workdir.name, f"to {' '.join(argv[: argv.index('--workdir') - 1])} {workdir.name}")
written(workdir, answer["files"])
held.write_text(json.dumps(answer["status"]))
sys.stderr.write(answer.get("stderr", ""))
if answer.get("interrupt"):
    os.kill(os.getppid(), signal.SIGINT)
    time.sleep(30)
sys.exit(answer.get("exit", 0))
