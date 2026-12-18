import json
from functools import cache
from pathlib import Path

from note import Formula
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
    return loaded


def failure(formula: Formula) -> str:
    return str(engine().eval(f"rendered({json.dumps(formula.tex)}, {json.dumps(formula.display)})"))
