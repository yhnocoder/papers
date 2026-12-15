import json
from collections.abc import Callable
from typing import Any, TextIO

from rich.console import Console, RenderableType


def write_result(stream: TextIO, value: object, readable: Callable[[Any], RenderableType] | None = None) -> None:
    console = Console(file=stream)
    if not console.is_terminal:
        stream.write(json.dumps(value, ensure_ascii=False) + "\n")
    elif readable is None:
        console.print_json(data=value, ensure_ascii=False)
    else:
        console.print(readable(value))
