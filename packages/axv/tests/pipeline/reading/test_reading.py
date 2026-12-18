import json
import re
from pathlib import Path

from pipeline.curate.test_curate import CANDIDATE, INTERESTED, KEPT, PROMOTED, UNSURE, WANTED, judged_through_main_text
from support.recalling import FIXTURES, recall, text
from support.served import Arxiv

from axv.pipeline.runtime.agents.skills import SKILLS

READING_FIXTURES = FIXTURES.parent / "reading"
GLOSSARY = READING_FIXTURES / "glossary.json"
SAVED_FIGURES = FIXTURES.parents[1] / "papers" / f"{WANTED}v1" / "figures"
FIGURE_FILES = ["ODE.svg", "sit_acceleration.svg", "jit_acceleration.svg", "cifar_acceleration.svg"]
SERVED = {f"https://export.arxiv.org/html/{WANTED}v1/{name}": (200, (SAVED_FIGURES / name).read_bytes(), "") for name in FIGURE_FILES}
CITED = [f"https://arxiv.org/html/{WANTED}v1/{name}" for name in FIGURE_FILES]
INTERESTED_NOTE, FEATURED_NOTE = "2612.16928", "2612.16829"


def written(paper):
    return {name: (READING_FIXTURES / paper / name).read_text() for name in ("note.md", "process.md", "drafts/draft.md", "drafts/reader-report.md")}


def featured_answer():
    files = written(FEATURED_NOTE)
    cited = iter(CITED)
    files["note.md"] = re.sub(r"\]\(https://arxiv\.org/html/[^)]+\)", lambda _match: f"]({next(cited)})", files["note.md"])
    files |= {f"papers/{WANTED}/figures/{name}.png": "seen" for name in FIGURE_FILES}
    row = json.loads((READING_FIXTURES / FEATURED_NOTE / "judged.jsonl").read_text()) | {"id": WANTED}
    return {"files": files, "judged": text([row])}


def interested_answer():
    files = written(INTERESTED_NOTE)
    files["note.md"] = "\n".join(line for line in files["note.md"].splitlines() if not line.startswith("![")) + "\n"
    row = json.loads((READING_FIXTURES / INTERESTED_NOTE / "judged.jsonl").read_text()) | {"id": UNSURE}
    return {"files": files, "judged": text([row])}


def curated(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    code, stdout, _stderr, _calls = recall(
        tmp_path, {"curate/review": [text([PROMOTED])], "curate/pick": [text([KEPT])]}, asked=[UNSURE, WANTED], command="curate"
    )
    assert code == 0
    with (tmp_path / "axv.toml").open("a") as config:
        config.write(f'\n[reading]\nglossary = "{GLOSSARY}"\n')
    return Path(json.loads(stdout)["result"])


def reading(tmp_path, plan, *arguments, asked=(UNSURE, WANTED), arxiv=None):
    return recall(tmp_path, {f"reading/{paper}": answers for paper, answers in plan.items()}, *arguments, asked=list(asked), command="reading", arxiv=arxiv)


def test_each_paper_gets_an_agent_of_its_tier_with_the_figures_axv_obtained_and_its_note_is_kept(tmp_path):
    curated(tmp_path)
    arxiv = Arxiv(**SERVED)
    code, stdout, stderr, calls = reading(tmp_path, {WANTED: [featured_answer()], UNSURE: [interested_answer()]}, arxiv=arxiv)
    summary = json.loads(stdout)
    assert code == 0
    models = {call["chunk"]: call["argv"][call["argv"].index("--model") + 1] for call in calls}
    assert models == {WANTED: "opus", UNSURE: "sonnet"}
    assert all("--no-subagents" not in call["argv"] for call in calls)
    work = Path(summary["work"]) / "reading" / "chunks"
    for paper, tier in ((WANTED, "featured"), (UNSURE, "interested")):
        assert (work / paper / ".skills" / "reading" / "instructions.md").read_text() == (SKILLS / "reading" / tier / "instructions.md").read_text()
        assert (work / paper / "glossary.json").read_text() == GLOSSARY.read_text()
    listing = (work / WANTED / "papers.md").read_text()
    assert all(f"`{url}`" in listing for url in CITED)
    assert sorted(path.name for path in (work / WANTED / "papers" / WANTED / "figures").glob("*.svg")) == sorted(FIGURE_FILES)
    assert "Left out 15 figures that could not be obtained" in stderr
    notes = {row["id"]: row for row in map(json.loads, Path(summary["reading"]["notes"]).read_text().splitlines())}
    assert {paper: row["tier"] for paper, row in notes.items()} == {UNSURE: "interested", WANTED: "featured"}
    assert [figure["src"] for figure in notes[WANTED]["figures"]] == CITED
    assert notes[UNSURE]["terms"][0]["id"] == "contraction-dimension"
    assert notes[UNSURE]["title"] == written(INTERESTED_NOTE)["note.md"].splitlines()[0].removeprefix("# ")
    kept = Path(summary["result"]) / "reading" / "notes" / WANTED
    assert (kept / "note.md").read_text() == featured_answer()["files"]["note.md"]
    assert (kept / "drafts" / "draft.md").is_file()
    assert summary["reading"]["statistics"]["counts"]["by_tier"] == {"featured": 1, "interested": 1}
    arxiv = Arxiv(**SERVED)
    code, _stdout, _stderr, _calls = reading(tmp_path, {WANTED: [featured_answer()], UNSURE: [interested_answer()]}, arxiv=arxiv)
    assert (code, [url for url in arxiv.requests if WANTED in url]) == (0, [])


def test_ids_narrow_a_day_to_the_papers_named_and_a_paper_curate_put_lower_is_refused(tmp_path):
    origin = curated(tmp_path)
    narrowed = ("2026-06-04",)
    code, stdout, _stderr, calls = reading(
        tmp_path, {WANTED: [featured_answer()]}, "--from", str(origin), "--ids", WANTED, asked=narrowed, arxiv=Arxiv(**SERVED)
    )
    summary = json.loads(stdout)
    assert (code, [call["chunk"] for call in calls]) == (0, [WANTED])
    assert (summary["date"], summary["ids"], summary["result"].split("/runs/")[1].split("/")[0]) == ("2026-06-04", [WANTED], "date-2026-06-04")
    tiers = origin / "curate" / "tiers.jsonl"
    tiers.write_text(tiers.read_text().replace('"tier": "interested"', '"tier": "related"'))
    code, _stdout, stderr, calls = reading(tmp_path, {}, "--from", str(origin), "--ids", UNSURE, asked=narrowed)
    assert (code, calls) == (1, [])
    assert f"put these lower: {UNSURE} (Related)" in stderr


def test_a_note_that_fails_the_check_is_written_again_and_its_attempts_stay_numbered_when_the_run_goes_on(tmp_path):
    curated(tmp_path)
    broken = interested_answer()
    broken["files"] = {**broken["files"], "note.md": broken["files"]["note.md"].replace("[[nvfp4|NVFP4]]", "[[fp4-format|NVFP4]]")}
    plan = {WANTED: [featured_answer()], UNSURE: [broken, broken]}
    code, stdout, _stderr, _calls = reading(tmp_path, plan, "--interested-model", "haiku", arxiv=Arxiv(**SERVED))
    first = json.loads(stdout)
    assert code == 3
    assert "[[fp4-format]] 既不在术语表里" in first["reading"]["attempts"][UNSURE][0]["problems"][0]
    code, stdout, _stderr, calls = reading(tmp_path, {UNSURE: [interested_answer()]}, "--resume", first["run"])
    summary = json.loads(stdout)["reading"]
    assert (code, [call["chunk"] for call in calls]) == (0, [UNSURE])
    assert calls[0]["argv"][calls[0]["argv"].index("--model") + 1] == "haiku"
    assert [(each["number"], each["passed"]) for each in summary["attempts"][UNSURE]] == [(1, False), (2, False), (3, True)]
    described = json.loads((Path(first["result"]) / "run.json").read_text())
    assert (described["reading"]["interested_model"], described["reading"]["featured_model"], "model" in described) == ("haiku", "opus", False)
