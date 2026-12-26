import json
import sys
from pathlib import Path
from time import monotonic, sleep

paper, key = sys.argv[1:]
reply = Path("response.json")
request = Path("request.tmp")
request.write_text(json.dumps([paper, key]))
request.replace("request.json")
deadline = monotonic() + 180
while not reply.exists():
    if monotonic() >= deadline:
        raise TimeoutError(key)
    sleep(0.25)
print(reply.read_text())
reply.unlink()
