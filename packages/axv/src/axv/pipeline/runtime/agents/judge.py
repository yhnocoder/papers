import errno
import json
import math
import os
import shlex
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from axv.common.progress import Board
from axv.pipeline.runtime.agents.audit import field, outside
from axv.pipeline.runtime.agents.chunks import chunk_folders, chunk_skills, kept_skill_of
from axv.pipeline.runtime.agents.history import USAGE_FIELDS, Attempt, read_attempts, record_attempt
from axv.pipeline.runtime.agents.processes import Children
from axv.pipeline.runtime.agents.skills import CHECK, INSTRUCTIONS, SKILL_FILE, TASTE
from axv.pipeline.runtime.phrases import counted, one_line
from axv.pipeline.runtime.runs import Run, recorded
from axv.skills.checking import JUDGED

AGENTRUN = "agentrun"
AGENTRUN_INSTALL = "https://github.com/yhnocoder/agentrun#install"
PROMPT = "读 {skill}，按它做；只在当前目录读写。"
EXTRA = f"\n\n这一次的额外要求：{{extra}}\n它和 {TASTE}、{INSTRUCTIONS} 冲突时，以这条要求为准；它没有提到的地方，仍然按 {TASTE} 和 {INSTRUCTIONS} 判断。"
ATTEMPTS = 2
AGENT_FINISHED = "finished"
LIMIT = "limit"
INTERRUPTED = "interrupted"
CHECK_SECONDS = 120
EXIT_STATUSES = {0: AGENT_FINISHED, 1: "failed", 2: "rejected", 3: "timeout", 4: LIMIT}
REJECTED = "rejected"
UNKNOWN_MODEL = "unknown_model"
UNKNOWN_MODEL_MARK = "[claude-code:unrecognized_model]"
CANNOT_START = "cannot_start"
START_REASONS = {
    errno.ENOENT: "it does not exist",
    errno.EACCES: "it is not executable",
    errno.ENOEXEC: "it is not a program this machine can run; a script must start with #! and the path of its interpreter",
}
MISSING_INTERPRETER = "the interpreter that its #! line names does not exist"
PYTHON_WRAPPER = '#!/bin/sh\nexec {interpreter} "$@"\n'
LOGS = "logs"
SESSIONS = "sessions"


@dataclass(frozen=True, slots=True)
class Agent:
    executable: str | None
    model: str
    extra: str | None
    timeout: float
    python: Path
    skill: Path
    subagents: bool


def find_agentrun(variables: Mapping[str, str]) -> str | None:
    folders = variables.get("PATH", "").split(os.pathsep)
    present = (str(Path(folder) / AGENTRUN) for folder in folders if folder and os.path.lexists(Path(folder) / AGENTRUN))
    return shutil.which(AGENTRUN, path=variables.get("PATH")) or next(present, None)


def logged_attempt(log: Path) -> tuple[str, int]:
    chunk, _, number = log.name.removesuffix(".jsonl").rpartition(".")
    return chunk, int(number) if number.isdigit() else 0


def start_problem(executable: str | None, error: OSError | None) -> str:
    if executable is None or error is None:
        return f"cannot start {AGENTRUN}: it is not in PATH; axv starts each agent with it. Install it: {AGENTRUN_INSTALL}"
    reason = START_REASONS.get(error.errno or 0, "the system refused to run it")
    if error.errno == errno.ENOENT and Path(executable).exists():
        reason = MISSING_INTERPRETER
    return f"cannot start {AGENTRUN} at {executable}: {reason} ([Errno {error.errno}] {error.strerror})"


def prompt_of(agent: Agent) -> str:
    return PROMPT.format(skill=agent.skill / SKILL_FILE) + (EXTRA.format(extra=agent.extra) if agent.extra else "")


def agentrun_command(executable: str, agent: Agent, chunk: Path, raw: Path, sessions: Path) -> list[str]:
    return [
        executable,
        "claude-code",
        "--cwd",
        str(chunk),
        "--model",
        agent.model,
        "--timeout",
        str(math.ceil(agent.timeout)),
        *([] if agent.subagents else ["--no-subagents"]),
        "--path",
        str(agent.python),
        "--env",
        "PYTHONDONTWRITEBYTECODE=1",
        "--env",
        "CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1",
        "--format",
        "jsonl",
        "--raw",
        str(raw),
        "--session-dir",
        str(sessions),
        "--prompt",
        prompt_of(agent),
    ]


def install_python(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    wrapper = folder / "python3"
    wrapper.write_text(PYTHON_WRAPPER.format(interpreter=shlex.quote(sys.executable)), encoding="utf-8")
    wrapper.chmod(0o755)
    return folder


def check_problems(script: Path, *arguments: str) -> list[str]:
    try:
        finished = subprocess.run([sys.executable, "-B", str(script), *arguments], capture_output=True, text=True, check=False, timeout=CHECK_SECONDS)  # noqa: S603
    except subprocess.TimeoutExpired:
        return [f"{CHECK} did not finish within {CHECK_SECONDS} seconds"]
    if finished.returncode == 0:
        return []
    return [line for line in (finished.stderr or finished.stdout).splitlines() if line.strip()] or [f"{CHECK} exited with {finished.returncode}"]


def guideline_problems(kept: Path, taste: Path | None, instructions: Path) -> list[str]:
    guidelines = [path for path in (taste, instructions) if path is not None]
    if missing := [f"{path} is not a file" for path in guidelines if not path.is_file()]:
        return missing
    return check_problems(kept / CHECK, "--guideline", *map(str, guidelines))


def chunk_problems(run: Run, chunk: Path) -> list[str]:
    return check_problems(kept_skill_of(run, chunk.name) / CHECK, str(chunk))


def passed_chunks(run: Run) -> list[str]:
    return [chunk.name for chunk in chunk_folders(run) if (chunk / JUDGED).exists() and not chunk_problems(run, chunk)]


def blocker_of(status: str, errors: str) -> str:
    if status == REJECTED:
        return REJECTED
    if UNKNOWN_MODEL_MARK in errors:
        return UNKNOWN_MODEL
    return ""


def parsed(line: bytes) -> object:
    try:
        return json.loads(line)
    except ValueError:
        return None


def usage_of(end: object) -> dict[str, float]:
    reported = field(end, "usage")
    numbers = {name: field(reported, name) for name in USAGE_FIELDS}
    return {name: value for name, value in numbers.items() if isinstance(value, int | float) and not isinstance(value, bool)}


def attempt_line(each: Attempt) -> str:
    detail = f" ({each.detail})" if each.detail else ""
    if each.passed:
        verdict = ", and passed the check"
    elif each.status in (INTERRUPTED, LIMIT):
        verdict = ""
    elif each.blocker:
        verdict = ", and the agent could not work"
    else:
        verdict = f", and failed the check with {counted(len(each.problems), 'problem')}, the first: {one_line(each.problems[0], 120)}"
    strayed = f"; it used paths outside its folder: {', '.join(each.outside)}" if each.outside else ""
    return f"{each.chunk}: attempt {each.number} {each.status}{detail} after {each.seconds:g} seconds{verdict}{strayed}"


class Judge:
    def __init__(self, agents: Mapping[str, Agent], run: Run, clock: Callable[[], datetime], invocation: int) -> None:
        self.agents = agents
        self.run = run
        self.board = Board.silent()
        self.clock = clock
        self.invocation = invocation
        self.children = Children()
        self.lock = threading.Lock()
        self.history: dict[str, list[Attempt]] = {}
        for each in read_attempts(run.result):
            self.history.setdefault(each.chunk, []).append(each)
        self.limited = threading.Event()
        self.setup: Attempt | None = None
        self.signal: int | None = None
        self.given_up: set[str] = set()
        (run.result / LOGS).mkdir(exist_ok=True)
        (run.work / LOGS).mkdir(exist_ok=True)
        (run.work / SESSIONS).mkdir(exist_ok=True)

    def halted(self) -> bool:
        return self.children.stopping.is_set() or self.limited.is_set() or self.setup is not None

    def judge(self, chunks: Sequence[Path], concurrency: int, board: Board) -> None:
        self.board = board
        try:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(self.chunk, chunks))
        finally:
            self.children.close()

    def interrupt(self, signum: int) -> None:
        with self.lock:
            if self.signal is not None:
                return
            self.signal = signum
        self.board.say("Interrupted; stopping the agents at work")
        self.children.stop()

    def chunk(self, chunk: Path) -> None:
        number = self.last_number(chunk.name)
        tries = 0
        while tries < ATTEMPTS and not self.halted():
            number += 1
            self.board.start(chunk.name, f"attempt {number}")
            each = self.attempt(chunk, number)
            if each is None:
                return
            with self.lock:
                record_attempt(self.run.result, each)
                self.history.setdefault(chunk.name, []).append(each)
            self.board.end(chunk.name, attempt_line(each))
            if each.passed:
                self.board.finish(ok=True)
                return
            if each.status == LIMIT:
                self.reach_limit()
                return
            if each.blocker:
                self.fail_setup(each)
                return
            if each.status == INTERRUPTED:
                return
            tries += 1
        if tries == ATTEMPTS:
            self.given_up.add(chunk.name)
            self.board.finish(ok=False)

    def last_number(self, chunk: str) -> int:
        recorded = [each.number for each in self.history.get(chunk, [])]
        logged = [number for name, number in map(logged_attempt, (self.run.result / LOGS).glob(f"{chunk}.*.jsonl")) if name == chunk]
        return max([*recorded, *logged], default=0)

    def reach_limit(self) -> None:
        with self.lock:
            first = not self.limited.is_set()
            self.limited.set()
        if first:
            self.board.say("An agent reached the usage limit; no more sessions start, and the ones at work finish")

    def fail_setup(self, each: Attempt) -> None:
        with self.lock:
            first = self.setup is None
            self.setup = self.setup or each
        if first:
            self.board.say(f"The agents cannot run here ({each.status}: {each.detail}); no more sessions start")

    def attempt(self, chunk: Path, number: int) -> Attempt | None:
        name = f"{chunk.name}.{number}"
        log, errors, raw = self.run.result / LOGS / f"{name}.jsonl", self.run.result / LOGS / f"{name}.stderr.txt", self.run.work / LOGS / f"{name}.raw.jsonl"
        started_at = self.clock().isoformat(timespec="seconds")
        ends: list[object] = []

        def on_line(line: bytes) -> None:
            event = parsed(line)
            summary = field(event, "summary")
            if field(event, "type") == "tool_start" and isinstance(summary, str):
                self.board.doing(chunk.name, summary)
            if field(event, "type") == "end":
                ends.append(event)

        started = time.monotonic()
        agent = self.agents[chunk_skills(self.run)[chunk.name]]
        executable = agent.executable
        if executable is None:
            return self.unstarted(chunk, number, started_at, start_problem(None, None))
        with log.open("wb") as events:
            ended = self.children.run(agentrun_command(executable, agent, chunk, raw, self.run.work / SESSIONS), events, errors, on_line)
        if ended.unstarted is not None:
            return self.unstarted(chunk, number, started_at, start_problem(executable, ended.unstarted))
        if ended.code is None:
            log.unlink(missing_ok=True)
            errors.unlink(missing_ok=True)
            return None
        seconds = round(time.monotonic() - started, 1)
        status = EXIT_STATUSES.get(ended.code, f"exit {ended.code}")
        if ended.stopped and status != AGENT_FINISHED:
            status = INTERRUPTED
        problems = chunk_problems(self.run, chunk)
        passed = not problems
        end = ends[-1] if ends else None
        written = errors.read_text(encoding="utf-8", errors="replace") if errors.exists() else ""
        session = field(end, "session_id")
        reported = field(end, "detail")
        detail = reported if isinstance(reported, str) and reported else written
        if status == REJECTED and written.strip() and written.strip() not in detail:
            detail = f"{detail}; agentrun says: {written}"
        shown = "" if status in (AGENT_FINISHED, INTERRUPTED) else one_line(detail)
        kept = [] if status == INTERRUPTED and not passed else problems
        return Attempt(
            chunk=chunk.name,
            number=number,
            invocation=self.invocation,
            started_at=started_at,
            status=status,
            seconds=seconds,
            passed=passed,
            problems=kept,
            outside=outside(chunk, raw),
            log=recorded(log, self.run.folder),
            detail=shown,
            blocker=blocker_of(status, written),
            usage=usage_of(end),
            session=session if isinstance(session, str) else "",
        )

    def unstarted(self, chunk: Path, number: int, started_at: str, detail: str) -> Attempt:
        log = self.run.result / LOGS / f"{chunk.name}.{number}.jsonl"
        log.touch()
        return Attempt(
            chunk=chunk.name,
            number=number,
            invocation=self.invocation,
            started_at=started_at,
            status=CANNOT_START,
            seconds=0,
            passed=False,
            problems=[],
            outside=[],
            log=recorded(log, self.run.folder),
            detail=detail,
            blocker=CANNOT_START,
        )
