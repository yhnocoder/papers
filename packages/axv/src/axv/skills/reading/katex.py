import atexit
import json
from functools import cache
from pathlib import Path

from py_mini_racer import MiniRacer

KATEX = Path(__file__).with_name("katex.min.js")
RENDERED = """function rendered(tex, display) {
  try {
    katex.renderToString(tex, {displayMode: display, throwOnError: true});
    return "";
  } catch (error) {
    return String(error.message);
  }
}"""


@cache
def engine() -> MiniRacer:
    loaded = MiniRacer()
    loaded.eval(KATEX.read_text(encoding="utf-8"))
    loaded.eval(RENDERED)
    atexit.register(loaded.close)
    return loaded


def failure(tex: str, *, display: bool) -> str:
    return str(engine().eval(f"rendered({json.dumps(tex)}, {json.dumps(display)})"))
