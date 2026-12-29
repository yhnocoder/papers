from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import wraps

from httpx import HTTPError
from prefect import get_run_logger
from prefect.artifacts import create_table_artifact
from prefect.exceptions import PrefectException
from prefect.runtime import task_run

from .recovery import guard

TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")
LABELS = ("输入", "输出", "缓存读取", "缓存写入")
SCOPE = {"all": "完整", "main_only": "仅主笔", "unknown": "范围未知", None: "未报告"}


@dataclass
class Attempt:
    stage: str
    task: str
    model: str
    status: str
    usage: dict


FLOW = ContextVar[list[Attempt]]("flow_usage")
TASK = ContextVar[list[Attempt]]("task_usage")
STAGE = ContextVar[str]("stage")


def row(label: str, attempts: list[Attempt]) -> dict:
    def total(key):
        values = [a.usage.get(key) for a in attempts]
        known = [v for v in values if v is not None]
        return sum(known) if known or not values else None

    def coverage(key):
        if not attempts:
            return "无调用"
        scopes = []
        for a in attempts:
            reported = (
                a.usage.get("cost_usd") is not None
                if key == "cost"
                else any(a.usage.get(k) is not None for k in TOKENS)
            )
            scope = (a.usage.get("coverage") or {}).get(key, "unknown") if reported else None
            scopes.append(SCOPE.get(scope, "范围未知"))
        return " / ".join(dict.fromkeys(scopes))

    cost = total("cost_usd")
    counts = [total(key) for key in TOKENS]
    return {
        "项目": label,
        "调用": len(attempts),
        "USD": round(cost, 9) if cost is not None else None,
        "费用范围": coverage("cost"),
        "Tokens": sum(v or 0 for v in counts) if any(v is not None for v in counts) else None,
        **dict(zip(LABELS, counts)),
        "用量范围": coverage("tokens"),
    }


def publish(level: str, attempts: list[Attempt]):
    try:
        groups = defaultdict(list)
        for i, a in enumerate(attempts, 1):
            label = {"Task": f"{i} · {a.model} · {a.status}", "Flow": a.task, "Daily": a.stage}[level]
            groups[label].append(a)
        rows = [row("合计", attempts), *(row(name, items) for name, items in groups.items())]
        create_table_artifact(
            table=rows,
            description=f"{level} · 本次 Agent 用量（含失败和切换，缓存复用不计费）。只合计已报告值，空白表示未报告。",
        )
    except (OSError, RuntimeError, ValueError, HTTPError, PrefectException) as exc:
        get_run_logger().warning("无法写入用量表：%s", exc)


@contextmanager
def account(level: str):
    items = []
    current = TASK if level == "Task" else FLOW
    parent = FLOW.get(None)
    token = current.set(items)
    try:
        yield
    finally:
        current.reset(token)
        if parent is not None:
            parent.extend(items)
        publish(level, items)


def measured(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        stage = fn.__name__.removesuffix("_flow")
        token = STAGE.set(stage)
        try:
            with guard(), account("Daily" if stage == "daily" else "Flow"):
                return fn(*args, **kwargs)
        finally:
            STAGE.reset(token)

    return wrapper


def record_usage(model: str, end: dict):
    usage = end.get("usage") or {}
    attempt = Attempt(STAGE.get("agent"), str(task_run.name), model, end.get("status", "中断"), usage)
    items = TASK.get(None)
    if items is not None:
        items.append(attempt)
    summary = row(model, [attempt])
    cost = summary["USD"]
    get_run_logger().info(
        "%s · %s · %s tokens（%s） · %s",
        model,
        attempt.status,
        summary["Tokens"] if summary["Tokens"] is not None else "—",
        summary["用量范围"],
        f"${cost:.6f}（{summary['费用范围']}）" if cost is not None else "费用未报告",
    )
