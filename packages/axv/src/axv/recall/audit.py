import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import cast

PATH_KEYS = ("file_path", "path", "notebook_path")
ABSOLUTE = re.compile(r"(?<![\w./*?\]}-])(/[^\s'\"`;|&<>()]+)")
HARMLESS = ("/dev/null",)


def tool_uses(raw: Path) -> Iterator[tuple[str, dict[str, object]]]:
    if not raw.exists():
        return
    for line in raw.read_bytes().splitlines():
        try:
            event: object = json.loads(line)
        except ValueError:
            continue
        message = field(event, "message")
        content = field(message, "content")
        for block in cast("list[object]", content) if isinstance(content, list) else []:
            tool_input = field(block, "input")
            if field(block, "type") == "tool_use" and isinstance(tool_input, dict):
                yield str(field(block, "name")), cast("dict[str, object]", tool_input)


def field(value: object, name: str) -> object:
    return cast("dict[str, object]", value).get(name) if isinstance(value, dict) else None


def named_paths(tool_input: dict[str, object]) -> list[str]:
    paths = [value for key in PATH_KEYS if isinstance(value := tool_input.get(key), str)]
    command = tool_input.get("command")
    if isinstance(command, str):
        paths += ABSOLUTE.findall(command)
        paths += [".."] if re.search(r"(^|[\s/'\"])\.\.(/|\s|$)", command) else []
    return paths


def outside(chunk: Path, raw: Path) -> list[str]:
    inside = chunk.resolve()
    found: list[str] = []
    for name, tool_input in tool_uses(raw):
        for path in named_paths(tool_input):
            if path in HARMLESS:
                continue
            resolved = (inside / path).resolve()
            if resolved != inside and inside not in resolved.parents:
                found.append(f"{name}: {path}")
    return list(dict.fromkeys(found))
