import fcntl
import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from .config import library_dir
from .feature_progress import stopping
from .papers import Paper, resolve
from .papers.fetch import valid


def translate(paper: Paper | str) -> Path:
    if isinstance(paper, str):
        paper = resolve(paper)
    folder = library_dir() / "translations" / paper.id[:4]
    output = folder / f"{paper.name}.zh.pdf"
    if valid(output, "pdf"):
        return output

    executable = shutil.which("tongtu")
    if not executable:
        raise RuntimeError("找不到 tongtu，请先安装通途并检查 PATH")
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f".{paper.name}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"{paper.name} 正在翻译") from None
        if valid(output, "pdf"):
            return output
        source = _run(executable, paper)
        with TemporaryDirectory(dir=folder) as temp:
            candidate = Path(temp) / output.name
            shutil.copyfile(source, candidate)
            if not valid(candidate, "pdf"):
                raise RuntimeError(f"{paper.name} 的中文 PDF 不完整")
            candidate.replace(output)
    return output


def _run(executable: str, paper: Paper) -> Path:
    def status() -> dict:
        result = subprocess.run(
            [executable, "status", paper.name, "--json"], check=False, capture_output=True, text=True, timeout=30
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or f"tongtu status 退出码 {result.returncode}")
        data = json.loads(result.stdout)
        if (data["arxiv_id"], data["version"]) != (paper.id, paper.version):
            raise RuntimeError(f"通途返回的论文版本与 {paper.name} 不符")
        if data["running"]:
            raise RuntimeError(f"通途正在翻译 {paper.name}")
        return data

    data = status()
    if data["state"] == "ok" and data["pdf"] and valid(Path(data["pdf"]), "pdf"):
        return Path(data["pdf"])
    if os.getenv("AXV2_OFFLINE") == "1":
        raise RuntimeError(f"离线模式下找不到 {paper.name} 的中文译文")
    with subprocess.Popen(
        [executable, "run", paper.name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    ) as job:
        try:
            deadline = monotonic() + 3600
            while True:
                if stopping():
                    raise InterruptedError("Translation interrupted")
                try:
                    log, _ = job.communicate(timeout=1 if os.getenv("AXV_FEATURE_PROGRESS") else 3600)
                    break
                except subprocess.TimeoutExpired:
                    if monotonic() >= deadline:
                        raise
        except BaseException:
            job.terminate()
            try:
                job.wait(timeout=5)
            except subprocess.TimeoutExpired:
                job.kill()
            raise
    data = status()
    if job.returncode == 0 and data["state"] == "ok" and data["pdf"]:
        return Path(data["pdf"])
    reason = next((s["message"] for s in data["stages"] if s["name"] == data["stage"]), "")
    detail = reason or log.strip()[-500:] or f"退出码 {job.returncode}"
    raise RuntimeError(f"{paper.name} · {data['stage'] or 'tongtu'} · {detail}")
