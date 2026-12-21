import json
import shutil
from dataclasses import replace
from pathlib import Path

from support.configs import merged, written_config
from support.recalling import agentrun_calls, fake_agentrun, ran_in, text

FIXTURES = Path(__file__).parents[1] / "fixtures"
SAVED = FIXTURES / "pipeline" / "compose"
OPSD_FIGURES = FIXTURES / "skills" / "reading" / "2612.17319" / "papers" / "2612.17319" / "figures"
DAY = "2026-12-11"
FEATURED, OTHER_FEATURED = "2612.16829", "2612.17319"
NOTED = ("2612.15723", "2612.16928", "2612.17241")
UNNOTED = ("2612.16055", "2612.16310")
RELATED = ("2612.16382", "2612.16666", "2612.16786", "2612.17343")
OUT_BY_MAIN_TEXT, OUT_BY_ABSTRACT = "2612.16406", "2612.16851"
KNOWN_OPSD = {
    "term": "On-policy self-distillation",
    "en": "On-Policy Self-Distillation (OPSD)",
    "def": (
        "模型在自己采样的回答上，逐 token 拟合同一模型在额外看到特权上下文（如标准答案、解题过程）时给出的分布，"
        "老师和学生是同一个模型。常用来在不训独立老师的情况下提升准确率、缩短推理。"
    ),
}
READING_RUNS = SAVED / "data" / "reading" / "runs" / f"date-{DAY}"
LATEST_NOTES = {
    FEATURED: READING_RUNS / "20261217T144636Z" / "reading" / "notes" / FEATURED,
    OTHER_FEATURED: READING_RUNS / "20261218T112856Z" / "reading" / "notes" / OTHER_FEATURED,
    "2612.17241": READING_RUNS / "20261217T143030Z" / "reading" / "notes" / "2612.17241",
}


def answers():
    guides = {tier: (SAVED / "answers" / "guides" / f"{tier}.md").read_text() for tier in ("featured", "interested", "related")}
    return guides, (SAVED / "answers" / "abstracts.jsonl").read_text()


def editing_answer(tiers, same=()):
    guides, _abstracts = answers()
    return {"files": {f"guides/{tier}.md": guides[tier] for tier in tiers}, "judged": text([{"id": "editing", "same": list(same)}])}


def related_answer():
    guides, _abstracts = answers()
    return {"files": {"guides/related.md": guides["related"]}, "judged": text([{"id": "related"}])}


def abstracts_answer(papers=RELATED):
    _guides, abstracts = answers()
    return text([row for row in map(json.loads, abstracts.splitlines()) if row["id"] in papers])


def laid_out(tmp_path, glossary=None, settings=None, *, default_folders=False):
    cache = tmp_path / "home" / ".cache" / "axv"
    shutil.copytree(SAVED / "data", cache if default_folders else tmp_path / "data")
    papers = tmp_path / "papers"
    shutil.copytree(SAVED / "papers", papers)
    shutil.copytree(OPSD_FIGURES, papers / f"{OTHER_FEATURED}v1" / "figures")
    folders = {"papers": {"dir": papers}} | ({} if default_folders else {"pipeline": {"dir": "data"}})
    written_config(tmp_path / "axv.toml", merged(folders, settings or {}))
    cached = cache / "glossary.json"
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"terms": glossary or []}, ensure_ascii=False))
    return cached


def compose(tmp_path, plan, *arguments, **given):
    fake_agentrun(tmp_path, plan)
    ran = ran_in(tmp_path, "compose", DAY, "--concurrency", "1", *arguments, **given)
    return replace(ran, calls=agentrun_calls(tmp_path))


def edition_of(tmp_path, summary):
    return json.loads((tmp_path / "data" / summary["result"] / "edition" / "edition.json").read_text())


def papers_of(edition):
    return {paper["basic"]["id"]: paper for paper in edition["papers"]}


def first_plan(editing=None):
    editing = editing or editing_answer(("featured", "interested"))
    return {"compose/editing": [editing], "compose/related": [related_answer()], "compose/abstracts-01": [abstracts_answer()]}


def first_run(tmp_path):
    plan = first_plan()
    ran = compose(tmp_path, plan)
    assert ran.code == 0
    return json.loads(ran.stdout), ran.calls
