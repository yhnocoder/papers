import json
import shutil
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import IO, Any

from axv.common.progress import Board
from axv.pipeline.runtime.agents.chunks import CHUNKS
from axv.pipeline.runtime.agents.history import Attempt, read_attempts, record_attempt
from axv.pipeline.runtime.agents.judge import CANNOT_START, INTERRUPTED, LOGS, logged_attempt
from axv.pipeline.runtime.agents.processes import Children, Ended
from axv.pipeline.runtime.phrases import one_line
from axv.pipeline.runtime.runs import Run, recorded
from axv.pipeline.translate.tongtu import (
    FETCH,
    OK,
    TONGTU,
    TONGTU_SOURCE,
    Snapshot,
    TongtuError,
    Verdict,
    fetch_command,
    fetched,
    ran,
    run_command,
    snapshot_of,
    spent,
)

TRANSLATED = "translated"
FAILED = "failed"
TRANSLATIONS = "translations.jsonl"
PDF = "pdf"
RUN_KIND = "run"


def pdf_name(paper: Mapping[str, Any]) -> str:
    return f"{paper['id']}v{paper['version']}.zh.pdf"


def start_problem(executable: str | None, error: OSError | None) -> str:
    if executable is None or error is None:
        return f"cannot start {TONGTU}: it is not in PATH; axv translates each paper with it. Install it: {TONGTU_SOURCE}"
    return f"cannot start {TONGTU} at {executable}: [Errno {error.errno}] {error.strerror}"


class Attempting:
    def __init__(self, translator: "Translator", paper: Mapping[str, Any], number: int, events: IO[str]) -> None:
        self.translator = translator
        self.paper = paper
        self.number = number
        self.events = events
        self.name = f"{paper['id']}.{number}"
        self.logs = translator.part.result / LOGS
        self.workdir = translator.part.work / CHUNKS / paper["id"]
        self.asked = f"{paper['id']}v{paper['version']}"
        self.started_at = translator.clock().isoformat(timespec="seconds")
        self.started = time.monotonic()
        self.commands = 0
        self.said = ""
        self.event({"type": "start", "time": self.started_at})

    def event(self, event: Mapping[str, Any]) -> None:
        self.events.write(json.dumps(event, ensure_ascii=False) + "\n")
        self.events.flush()

    def ended(self, status: str, *, passed: bool, detail: str = "", blocker: str = "", usage: dict[str, float] | None = None) -> Attempt:
        self.event({"type": "end", "status": status, "detail": detail, "usage": usage or {}})
        return Attempt(
            chunk=self.paper["id"],
            number=self.number,
            invocation=self.translator.invocation,
            started_at=self.started_at,
            status=status,
            seconds=round(time.monotonic() - self.started, 1),
            passed=passed,
            problems=[],
            outside=[],
            log=recorded(self.logs / f"{self.name}.jsonl", self.translator.part.folder),
            detail=detail,
            blocker=blocker,
            usage=usage or {},
        )

    def command(self, kind: str, argv: list[str]) -> Ended:
        self.commands += 1
        self.event({"type": "tool_start", "id": self.commands, "name": TONGTU, "summary": " ".join([TONGTU, *argv[1:3]])})

        def on_line(line: bytes) -> None:
            if text := line.decode(errors="replace").strip():
                self.translator.board.doing(self.paper["id"], text)
                self.event({"type": "output", "text": text})

        errors = self.logs / f"{self.name}.{kind}.stderr.txt"
        with (self.logs / f"{self.name}.{kind}.txt").open("wb") as output:
            ended = self.translator.children.run(argv, output, errors, on_line)
        self.said = one_line(errors.read_text(encoding="utf-8", errors="replace")) if errors.is_file() else ""
        self.event({"type": "tool", "id": self.commands, "exit": ended.code})
        return ended

    def snapshot(self, executable: str) -> Snapshot:
        return snapshot_of(executable, self.asked, self.workdir)

    def verdict(self, executable: str) -> Verdict | Ended:
        if self.snapshot(executable).named(FETCH).status != OK:
            ended = self.command(FETCH, fetch_command(executable, self.asked, self.workdir))
            if ended.code is None or ended.stopped:
                return ended
        found = fetched(self.snapshot(executable))
        if found is not None:
            return found
        ended = self.command(RUN_KIND, run_command(executable, self.asked, self.workdir, self.translator.agent_timeout))
        if ended.code is None or ended.stopped:
            return ended
        return ran(self.snapshot(executable), ended.code, self.said)


class Translator:
    def __init__(self, executable: str | None, part: Run, clock: Callable[[], datetime], invocation: int, agent_timeout: float) -> None:
        self.executable = executable
        self.part = part
        self.clock = clock
        self.invocation = invocation
        self.agent_timeout = agent_timeout
        self.board = Board.silent()
        self.children = Children()
        self.lock = threading.Lock()
        self.history: dict[str, list[Attempt]] = {}
        for each in read_attempts(part.result):
            self.history.setdefault(each.chunk, []).append(each)
        self.blocked: Attempt | None = None
        self.signal: int | None = None
        (part.result / LOGS).mkdir(exist_ok=True)

    def halted(self) -> bool:
        return self.children.stopping.is_set() or self.blocked is not None

    def translate(self, papers: Sequence[Mapping[str, Any]], concurrency: int, board: Board) -> None:
        self.board = board
        try:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(self.paper, papers))
        finally:
            self.children.close()

    def interrupt(self, signum: int) -> None:
        with self.lock:
            if self.signal is not None:
                return
            self.signal = signum
        self.board.say("Interrupted; stopping tongtu")
        self.children.stop()

    def paper(self, paper: Mapping[str, Any]) -> None:
        if self.halted():
            return
        number = self.last_number(paper["id"]) + 1
        self.board.start(paper["id"], f"attempt {number}")
        each = self.attempt(paper, number)
        if each is None:
            return
        with self.lock:
            record_attempt(self.part.result, each)
            self.history.setdefault(paper["id"], []).append(each)
            first_blocked = bool(each.blocker) and self.blocked is None
            self.blocked = self.blocked or (each if each.blocker else None)
        if first_blocked:
            self.board.say(f"tongtu cannot run here ({each.detail}); no more papers start")
        self.board.end(paper["id"], ended_line(each))
        if each.passed:
            self.board.finish(ok=each.status == TRANSLATED)

    def last_number(self, paper: str) -> int:
        recorded = [each.number for each in self.history.get(paper, [])]
        logged = [number for name, number in map(logged_attempt, (self.part.result / LOGS).glob(f"{paper}.*.jsonl")) if name == paper]
        return max([*recorded, *logged], default=0)

    def attempt(self, paper: Mapping[str, Any], number: int) -> Attempt | None:
        log = self.part.result / LOGS / f"{paper['id']}.{number}.jsonl"
        with log.open("w", encoding="utf-8") as events:
            attempting = Attempting(self, paper, number, events)
            if self.executable is None:
                return attempting.ended(CANNOT_START, passed=False, detail=start_problem(None, None), blocker=CANNOT_START)
            try:
                verdict = attempting.verdict(self.executable)
            except TongtuError as error:
                return attempting.ended(FAILED, passed=False, detail=str(error))
            if isinstance(verdict, Ended) and verdict.unstarted is not None:
                return attempting.ended(CANNOT_START, passed=False, detail=start_problem(self.executable, verdict.unstarted), blocker=CANNOT_START)
            if isinstance(verdict, Ended) and verdict.code is None and attempting.commands == 1:
                events.close()
                log.unlink()
                return None
            if isinstance(verdict, Ended):
                return attempting.ended(INTERRUPTED, passed=False)
            snapshot = attempting.snapshot(self.executable)
            self.keep(paper, verdict, snapshot)
            status = TRANSLATED if verdict.translated else FAILED
            return attempting.ended(status, passed=True, detail=verdict.reason or "", usage=spent(snapshot))

    def keep(self, paper: Mapping[str, Any], verdict: Verdict, snapshot: Snapshot) -> None:
        kept = None
        if verdict.translated and snapshot.pdf is not None:
            kept = self.part.result / PDF / pdf_name(paper)
            kept.parent.mkdir(exist_ok=True)
            shutil.copyfile(snapshot.pdf, kept)
        row = {
            "id": paper["id"],
            "title": paper["title"],
            "version": paper["version"],
            "translated": verdict.translated,
            "pdf": None if kept is None else recorded(kept, self.part.folder),
            "reason": verdict.reason,
            "pages": snapshot.pages if verdict.translated else None,
            "mode": snapshot.mode,
            "workdir": recorded(self.part.work / CHUNKS / paper["id"], self.part.folder),
            "usage": spent(snapshot),
        }
        with self.lock, (self.part.result / TRANSLATIONS).open("a", encoding="utf-8") as rows:
            rows.write(json.dumps(row, ensure_ascii=False) + "\n")


def ended_line(each: Attempt) -> str:
    if each.status == TRANSLATED:
        return f"{each.chunk}: translated after {each.seconds:g} seconds, ${each.usage.get('cost_usd', 0):.2f}"
    if each.passed:
        return f"{each.chunk}: not translated, since {each.detail}"
    if each.status == INTERRUPTED:
        return f"{each.chunk}: attempt {each.number} interrupted after {each.seconds:g} seconds"
    return f"{each.chunk}: attempt {each.number} {each.status}: {each.detail}"
