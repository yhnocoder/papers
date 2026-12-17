import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import cast

PATH_KEYS = ("file_path", "path", "notebook_path")
ABSOLUTE = re.compile(r"(?<![\w./*?\]}-])(/[^\s'\"`;|&<>()]+)")
HARMLESS = ("/dev/null",)
QUOTED_HEREDOC = re.compile(r"(?<!<)<<(-?)\s*(?:'([^'\n]+)'|\"([^\"\n]+)\"|\\(\w+))")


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
        command = without_quoted_heredocs(command)
        paths += ABSOLUTE.findall(command)
        paths += [".."] if re.search(r"(^|[\s/'\"])\.\.(/|\s|$)", command) else []
    return paths


def without_quoted_heredocs(command: str) -> str:
    kept: list[str] = []
    ends: list[tuple[str, bool]] = []
    for line in command.split("\n"):
        if ends:
            word, tabs = ends[0]
            if (line.lstrip("\t") if tabs else line) == word:
                ends.pop(0)
            continue
        kept.append(line)
        ends += [(next(filter(None, match.groups()[1:])), match[1] == "-") for match in QUOTED_HEREDOC.finditer(line)]
    return "\n".join(kept)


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
