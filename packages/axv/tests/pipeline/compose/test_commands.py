import hashlib
import json
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path

from support.configs import written_config
from support.edits import edited, rows_in, strings_edited
from support.recalling import agentrun_calls, fake_agentrun, ran_in, still_at_work, text
from support.running import Terminal, plain_lines

from axv.pipeline.runtime.agents.skills import packaged_instructions

FIXTURES = Path(__file__).parents[2] / "fixtures"
SAVED = FIXTURES / "pipeline" / "compose"
SAVED_DATA = "/Users/zach/Projects/papers/data"
OPSD_FIGURES = FIXTURES / "skills" / "reading" / "2612.17319" / "papers" / "2612.17319" / "figures"
DAY = "2026-12-10"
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


def laid_out(tmp_path, glossary=None, *, relative=False, default_folders=False):
    cache = tmp_path / "home" / ".cache" / "axv"
    data = cache if default_folders else tmp_path / "data"
    shutil.copytree(SAVED / "data", data)
    runs = sorted(data.rglob("run.json"))
    old, new = (f"{SAVED_DATA}/", "") if relative else (SAVED_DATA, str(data))
    moved = strings_edited([json.loads(run.read_text()) for run in runs], old, new)
    for run, content in zip(runs, moved, strict=True):
        run.write_text(json.dumps(content, ensure_ascii=False, indent=1))
    papers = tmp_path / "papers"
    shutil.copytree(SAVED / "papers", papers)
    shutil.copytree(OPSD_FIGURES, papers / f"{OTHER_FEATURED}v1" / "figures")
    written_config(tmp_path / "axv.toml", {"papers": {"dir": papers}} | ({} if default_folders else {"pipeline": {"dir": "data"}}))
    cached = cache / "glossary.json"
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(json.dumps({"terms": glossary or []}, ensure_ascii=False))
    return cached


def compose(tmp_path, plan, *arguments):
    fake_agentrun(tmp_path, plan)
    ran = ran_in(tmp_path, "compose", DAY, "--concurrency", "1", *arguments)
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


def test_an_edition_holds_every_paper_of_the_day_with_the_latest_note_of_each_and_its_figures_as_png(tmp_path):
    laid_out(tmp_path)
    summary, calls = first_run(tmp_path)
    models = {call["chunk"]: call["argv"][call["argv"].index("--model") + 1] for call in calls}
    assert models == {"editing": "opus", "related": "sonnet", "abstracts-01": "haiku"}
    edition = edition_of(tmp_path, summary)
    abstract_rows = rows_in(SAVED / "data" / f"recall/runs/date-{DAY}/20261217T023543Z/abstract/papers.jsonl")
    assert [paper["basic"]["id"] for paper in edition["papers"]] == sorted(row["id"] for row in abstract_rows)
    assert (edition["schema"], edition["date"], edition["feedback_seq"]) == (1, DAY, 0)
    assert edition["sources"]["curate"] == ["20261217T031923Z-2"]
    assert edition["sources"]["recall"] == ["20261217T023543Z", "20261217T031336Z"]
    papers = papers_of(edition)
    featured = papers[FEATURED]
    assert (featured["tier"], featured["pipeline"]["tier"], featured["pipeline"]["curate"]["tier"]) == ("featured", "featured", "featured")
    assert featured["featured"]["translation"] is True
    assert papers[OTHER_FEATURED]["featured"]["translation"] is False
    assert papers[OTHER_FEATURED]["pipeline"]["translate"] is None
    note = featured["featured"]["note"]
    assert note["title"] == (LATEST_NOTES[FEATURED] / "note.md").read_text().splitlines()[0].removeprefix("# ")
    assert sorted(note["figures"]) == [f"{FEATURED}-drawn-mechanism.png", f"{FEATURED}-terminal_bench_heuristics.png"]
    assert "https://arxiv.org" not in note["body"]
    assert f"]({FEATURED}-drawn-mechanism.png)" in note["body"]
    folder = tmp_path / "data" / summary["result"] / "edition"
    assert [path for path in folder.iterdir() if not path.is_file()] == []
    for path, figure in {**note["figures"], **papers[OTHER_FEATURED]["featured"]["note"]["figures"]}.items():
        picture = (folder / path).read_bytes()
        assert picture.startswith(b"\x89PNG")
        assert figure["sha256"] == hashlib.sha256(picture).hexdigest()
        assert figure["drawn"] == path.partition("-")[2].startswith("drawn-")
        assert figure["width"] > 0 < figure["height"]
    assert (folder / f"{OTHER_FEATURED}-qwen3_fig3_v3.png").read_bytes() == (OPSD_FIGURES / "qwen3_fig3_v3.png").read_bytes()
    assert papers["2612.17241"]["interested"]["note"]["title"] == (LATEST_NOTES["2612.17241"] / "note.md").read_text().splitlines()[0].removeprefix("# ")
    assert all(papers[paper]["interested"] is None and papers[paper]["related"]["abstract_zh"] is None for paper in UNNOTED)
    translated = {row["id"]: row["abstract_zh"] for row in map(json.loads, answers()[1].splitlines())}
    assert {paper: papers[paper]["related"]["abstract_zh"] for paper in RELATED} == {paper: translated[paper] for paper in RELATED}
    assert all(papers[paper]["related"]["abstract"] for paper in RELATED)
    by_main_text, by_abstract = papers[OUT_BY_MAIN_TEXT], papers[OUT_BY_ABSTRACT]
    assert (by_main_text["tier"], by_main_text["related"], by_main_text["pipeline"]["main_text"]["tier"]) == ("out", None, "out")
    assert (by_abstract["tier"], by_abstract["pipeline"]["main_text"], by_abstract["pipeline"]["abstract"]["interest"]) == ("out", None, "no")
    abstract_judged = {row["id"]: row for row in rows_in(SAVED / "data" / f"recall/runs/date-{DAY}/20261217T023543Z/abstract/judgments.jsonl")}
    assert by_abstract["out"]["summary"] == abstract_judged[OUT_BY_ABSTRACT]["summary"]
    assert by_abstract["basic"]["authors"] == next(row["authors"] for row in abstract_rows if row["id"] == OUT_BY_ABSTRACT)
    assert featured["basic"]["authors"] == "Daniel Scalena, Leon Engländer, Sarra Habchi, Patrick Lewis, Ahmet Üstün, Sophia Althammer"
    assert {paper["basic"]["version"] for paper in edition["papers"]} == {1}
    guides, _abstracts = answers()
    assert edition["guides"] == {tier: guides[tier].strip() + "\n" for tier in guides}
    coined = coined_terms()
    assert set(edition["terms"]) == coined
    glossary = json.loads((tmp_path / "home" / ".cache" / "axv" / "glossary.json").read_text())["terms"]
    assert {term["id"] for term in glossary} == coined


def test_each_agent_reads_only_its_own_instructions_and_the_guides_are_written_from_the_notes_alone(tmp_path):
    laid_out(tmp_path)
    summary, calls = first_run(tmp_path)
    tools = ["SKILL.md", "check.py", "checking.py", "guide.py", "instructions.md", "note.py", "schema.py"]
    for call in calls:
        skill = sorted(name.removeprefix(".skills/compose/") for name in call["files"] if name.startswith(".skills/"))
        assert skill == tools
    chunks = tmp_path / "data" / summary["work"] / "compose" / "chunks"
    for chunk in ("editing", "related", "abstracts-01"):
        kept = (chunks / chunk / ".skills" / "compose" / "instructions.md").read_text()
        assert kept == packaged_instructions("compose", chunk.removesuffix("-01")).read_text()
    editing = next(call["files"] for call in calls if call["chunk"] == "editing")
    noted = sorted([FEATURED, OTHER_FEATURED, *NOTED])
    assert sorted(name for name in editing if not name.startswith(".skills/")) == sorted(
        ["glossary.json", "glossary.md", "papers.jsonl", "papers.md", "terms.md", *(f"notes/{paper}.md" for paper in noted)]
    )
    asked = json.loads((chunks / "editing" / "papers.jsonl").read_text())
    assert {tier: [paper["id"] for paper in papers] for tier, papers in asked["guides"].items()} == {
        "featured": [FEATURED, OTHER_FEATURED],
        "interested": sorted(NOTED),
    }
    main_text = {row["id"]: row for row in rows_in(SAVED / "data" / f"recall/runs/date-{DAY}/20261217T031336Z/main-text/judgments.jsonl")}
    listing = (chunks / "editing" / "papers.md").read_text()
    assert all(main_text[paper]["summary"] not in listing for paper in noted)
    related = json.loads((chunks / "related" / "papers.jsonl").read_text())
    abstracts = {row["id"]: row["abstract"] for row in rows_in(SAVED / "data" / f"recall/runs/date-{DAY}/20261217T023543Z/abstract/papers.jsonl")}
    assert [paper["id"] for paper in related["papers"]] == list(RELATED)
    listing = (chunks / "related" / "papers.md").read_text()
    assert all(main_text[paper]["summary"] in listing and " ".join(abstracts[paper].split()) in listing for paper in RELATED)


def test_on_a_terminal_compose_sums_up_the_guides_abstracts_terms_and_edition_of_the_day(tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "300")
    laid_out(tmp_path)
    fake_agentrun(tmp_path, first_plan())
    ran = ran_in(tmp_path, "compose", DAY, "--concurrency", "1", stdout=Terminal())
    lines = plain_lines(ran.stdout)
    [run] = (tmp_path / "data" / "compose" / "runs" / f"date-{DAY}").iterdir()
    coined = {
        term["id"]
        for reading in READING_RUNS.iterdir()
        if reading.name != "20261217T135200Z"
        for row in rows_in(SAVED / "data" / f"reading/runs/date-{DAY}/{reading.name}/reading/notes.jsonl")
        for term in row["terms"]
    }
    curated = Counter(row["tier"] for row in rows_in(SAVED / "data" / f"curate/runs/date-{DAY}/20261217T031923Z-2/curate/tiers.jsonl") if row["tier"] != "out")
    day = rows_in(SAVED / "data" / f"recall/runs/date-{DAY}/20261217T023543Z/abstract/papers.jsonl")
    tiers = f"{curated['featured']} Featured, {curated['interested']} Interested, {curated['related']} Related, {len(day) - curated.total()} Out"
    assert ran.code == 0
    assert not ran.stdout.lstrip().startswith("{")
    assert f"Guides: Featured from {run.name}, Interested from {run.name}, Related from {run.name}" in lines
    assert f"{len(RELATED)} abstracts translated; {len(coined)} terms added to the glossary, 0 merged into others" in lines
    assert f"Edition: {run / 'edition'}, {tiers}; feedback up to 0" in lines
    assert (run / "edition" / "edition.json").is_file()
    [work] = (tmp_path / "data" / "compose" / "work").glob("*/*")
    with still_at_work(work):
        shown = ran_in(tmp_path, "status", f"compose/{work.parent.name}/{work.name}", stdout=Terminal()).stdout
    assert f"{len(answers()[0])} guides written, {len(RELATED)} abstracts translated" in plain_lines(shown)


def test_a_second_run_with_the_same_papers_asks_no_agent_and_keeps_the_guides_and_abstracts_of_the_first(tmp_path):
    laid_out(tmp_path)
    first, _calls = first_run(tmp_path)
    ran = compose(tmp_path, {})
    second = json.loads(ran.stdout)
    assert (ran.code, ran.calls) == (0, [])
    assert edition_of(tmp_path, second)["guides"] == edition_of(tmp_path, first)["guides"]
    assert (
        papers_of(edition_of(tmp_path, second))[RELATED[0]]["related"]["abstract_zh"]
        == papers_of(edition_of(tmp_path, first))[RELATED[0]]["related"]["abstract_zh"]
    )
    assert edition_of(tmp_path, second)["sources"]["compose"] == sorted([first["run"], second["run"]])
    ran = compose(tmp_path, {"compose/related": [related_answer()]}, "--rewrite", "related")
    assert ran.code == 0
    assert [call["chunk"] for call in ran.calls] == ["related"]
    ran = compose(tmp_path, {"compose/editing": [editing_answer(("interested",))]}, "--rewrite", "interested")
    assert ran.code == 0
    assert [call["chunk"] for call in ran.calls] == ["editing"]
    asked = json.loads((tmp_path / "data" / json.loads(ran.stdout)["work"] / "compose" / "chunks" / "editing" / "papers.jsonl").read_text())
    assert list(asked["guides"]) == ["interested"]


def coined_terms():
    return {
        term["id"]
        for run in READING_RUNS.iterdir()
        if run.name != "20261217T135200Z"
        for row in rows_in(SAVED / "data" / f"reading/runs/date-{DAY}/{run.name}/reading/notes.jsonl")
        for term in row["terms"]
    }


def test_with_the_data_folder_and_the_glossary_both_in_the_default_cache_the_merged_glossary_replaces_the_one_read(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    cached = laid_out(tmp_path, default_folders=True)
    ran = compose(tmp_path, first_plan())
    assert ran.code == 0, ran.stderr
    assert {term["id"] for term in json.loads(cached.read_text())["terms"]} == coined_terms()
    assert list(elsewhere.iterdir()) == []


def test_a_resumed_run_names_the_glossary_as_the_run_did_when_it_started(tmp_path):
    cached = laid_out(tmp_path, default_folders=True)
    unfinished = abstracts_answer(RELATED[1:])
    ran = compose(tmp_path, first_plan() | {"compose/abstracts-01": [unfinished, unfinished]})
    first = json.loads(ran.stdout)
    assert ran.code == 3
    ran = compose(tmp_path, {"compose/abstracts-01": [abstracts_answer()]}, "--resume", first["run"])
    resumed = json.loads(ran.stdout)
    assert ran.code == 0
    assert resumed["compose"]["glossary"] == first["compose"]["glossary"]
    assert cached.parent / resumed["compose"]["glossary"] == cached


def figure_of(tmp_path, summary, paper, tier, name):
    return papers_of(edition_of(tmp_path, summary))[paper][tier]["note"]["figures"][name]


def test_a_resumed_run_asks_again_only_the_agent_that_did_not_finish_and_then_puts_the_edition_together(tmp_path):
    laid_out(tmp_path)
    unfinished = abstracts_answer(RELATED[1:])
    ran = compose(tmp_path, first_plan() | {"compose/abstracts-01": [unfinished, unfinished]})
    first = json.loads(ran.stdout)
    assert (ran.code, (tmp_path / "data" / first["result"] / "edition").exists()) == (3, False)
    ran = compose(tmp_path, {"compose/abstracts-01": [abstracts_answer()]}, "--resume", first["run"])
    resumed = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls], resumed["result"]) == (0, ["abstracts-01"], first["result"])
    translated = {row["id"]: row["abstract_zh"] for row in map(json.loads, abstracts_answer().splitlines())}
    assert {paper: papers_of(edition_of(tmp_path, resumed))[paper]["related"]["abstract_zh"] for paper in RELATED} == translated
    guides, _abstracts = answers()
    assert edition_of(tmp_path, resumed)["guides"] == {tier: guides[tier].strip() + "\n" for tier in guides}


def test_a_run_stopped_halfway_goes_on_after_the_whole_data_folder_is_moved(tmp_path):
    laid_out(tmp_path, relative=True)
    unfinished = abstracts_answer(RELATED[1:])
    ran = compose(tmp_path, first_plan() | {"compose/abstracts-01": [unfinished, unfinished]})
    first = json.loads(ran.stdout)
    assert ran.code == 3
    (tmp_path / "data").rename(tmp_path / "moved")
    written_config(tmp_path / "axv.toml", {"pipeline": {"dir": "moved"}, "papers": {"dir": tmp_path / "papers"}})
    ran = compose(tmp_path, {"compose/abstracts-01": [abstracts_answer()]}, "--resume", first["run"])
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["abstracts-01"])
    edition = json.loads((tmp_path / "moved" / json.loads(ran.stdout)["result"] / "edition" / "edition.json").read_text())
    translated = {row["id"]: row["abstract_zh"] for row in map(json.loads, abstracts_answer().splitlines())}
    assert {paper: papers_of(edition)[paper]["related"]["abstract_zh"] for paper in RELATED} == translated


def test_a_run_is_resumed_only_by_its_own_name_and_with_what_it_was_started_with(tmp_path):
    laid_out(tmp_path)
    unfinished = abstracts_answer(RELATED[1:])
    ran = compose(tmp_path, first_plan() | {"compose/abstracts-01": [unfinished, unfinished]})
    name = json.loads(ran.stdout)["run"]
    ran = compose(tmp_path, {}, "--resume", name, "--rewrite", "related", "--feedback", str(tmp_path / "feedback.jsonl"))
    assert (ran.code, ran.calls) == (1, [])
    assert "--rewrite" in ran.stderr
    assert "--feedback" in ran.stderr
    absent = "20261214T000000Z"
    ran = compose(tmp_path, {}, "--resume", absent)
    assert (ran.code, ran.calls) == (1, [])
    assert f"no run named {absent}" in ran.stderr


def test_a_figure_that_changed_since_the_last_run_is_drawn_again_and_the_others_stay_as_they_were(tmp_path):
    laid_out(tmp_path)
    first, _calls = first_run(tmp_path)
    figures = tmp_path / "papers"
    shutil.copyfile(figures / "2612.16928v1" / "figures" / "latency.svg", figures / f"{FEATURED}v1" / "figures" / "terminal_bench_heuristics.svg")
    ran = compose(tmp_path, {})
    second = json.loads(ran.stdout)
    replaced = figure_of(tmp_path, second, FEATURED, "featured", f"{FEATURED}-terminal_bench_heuristics.png")
    assert ran.code == 0
    assert replaced == figure_of(tmp_path, first, "2612.16928", "interested", "2612.16928-latency.png")
    assert (tmp_path / "data" / second["result"] / "edition" / f"{FEATURED}-terminal_bench_heuristics.png").read_bytes().startswith(b"\x89PNG")
    kept = f"{FEATURED}-drawn-mechanism.png"
    assert figure_of(tmp_path, second, FEATURED, "featured", kept) == figure_of(tmp_path, first, FEATURED, "featured", kept)


def feedback_line(seq, paper, tier, created_at, kind="tier"):
    return json.dumps({"seq": seq, "paper": paper, "kind": kind, "tier": tier, "comment": None, "created_at": created_at}) + "\n"


def test_feedback_that_moves_a_paper_rewrites_only_the_guides_whose_papers_changed(tmp_path):
    laid_out(tmp_path)
    first, _calls = first_run(tmp_path)
    moved = NOTED[0]
    feedback = tmp_path / "feedback.jsonl"
    feedback.write_text(
        feedback_line(7, moved, "featured", "2026-12-11T08:00:00Z")
        + feedback_line(9, moved, "related", "2026-12-11T07:00:00Z")
        + feedback_line(10, moved, "unsure", "2026-12-11T09:00:00Z")
        + feedback_line(11, moved, None, "2026-12-11T10:00:00Z", kind="note_error")
    )
    editing = editing_answer(("featured", "interested"))
    title = (READING_RUNS / "20261217T143030Z" / "reading" / "notes" / moved / "note.md").read_text().splitlines()[0].removeprefix("# ")
    editing["files"]["guides/featured.md"] += f"\n[[@{moved}|{title}]]。\n"
    ran = compose(tmp_path, {"compose/editing": [editing]}, "--feedback", str(feedback))
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["editing"])
    asked = json.loads((tmp_path / "data" / summary["work"] / "compose" / "chunks" / "editing" / "papers.jsonl").read_text())
    assert sorted(asked["guides"]) == ["featured", "interested"]
    assert [paper["id"] for paper in asked["guides"]["featured"]] == sorted([FEATURED, OTHER_FEATURED, moved])
    edition = edition_of(tmp_path, summary)
    paper = papers_of(edition)[moved]
    assert (paper["tier"], paper["pipeline"]["tier"], paper["featured"], edition["feedback_seq"]) == ("featured", "interested", None, 11)
    assert paper["interested"]["note"]["title"]
    assert paper["related"]["abstract_zh"] is None
    assert edition["guides"]["related"] == edition_of(tmp_path, first)["guides"]["related"]


def test_feedback_that_moves_only_a_related_paper_asks_only_the_agent_of_the_related_guide(tmp_path):
    laid_out(tmp_path)
    first, _calls = first_run(tmp_path)
    feedback = tmp_path / "feedback.jsonl"
    feedback.write_text(feedback_line(3, RELATED[0], "out", "2026-12-11T08:00:00Z"))
    ran = compose(tmp_path, {"compose/related": [related_answer()]}, "--feedback", str(feedback))
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["related"])
    asked = json.loads((tmp_path / "data" / summary["work"] / "compose" / "chunks" / "related" / "papers.jsonl").read_text())
    assert [paper["id"] for paper in asked["papers"]] == list(RELATED[1:])
    edition = edition_of(tmp_path, summary)
    assert {tier: edition["guides"][tier] for tier in ("featured", "interested")} == {
        tier: edition_of(tmp_path, first)["guides"][tier] for tier in ("featured", "interested")
    }
    assert all(edition["guides"].values())


def test_an_edition_is_refused_when_the_translation_is_of_another_version_than_the_edition_shows(tmp_path):
    laid_out(tmp_path)
    kept = tmp_path / "data" / "translate" / "runs" / f"date-{DAY}" / "20261218T114304Z" / "translate" / "translations.jsonl"
    kept.write_text(text(row | {"version": 2} for row in rows_in(kept)))
    ran = compose(tmp_path, first_plan())
    assert ran.code == 1
    assert f"{FEATURED} is marked as translated, but translate translated v2 and the edition has v1" in ran.stderr


def test_a_new_term_that_means_a_glossary_term_takes_its_id_in_the_notes_and_the_glossary_keeps_its_definition(tmp_path):
    earlier = rows_in(SAVED / "data" / f"reading/runs/date-{DAY}/20261218T112856Z/reading/notes.jsonl")[0]["terms"]
    known = {"id": "on-policy-self-distillation", **KNOWN_OPSD}
    cached = laid_out(tmp_path, [known])
    same = [{"terms": ["on-policy-self-distillation", "opsd"], "keep": "on-policy-self-distillation", "better": "opsd"}]
    editing = editing_answer(("featured", "interested"), same)
    editing["files"]["guides/featured.md"] = edited(editing["files"]["guides/featured.md"], "[[opsd|", "[[on-policy-self-distillation|")
    plan = first_plan(editing)
    ran = compose(tmp_path, plan)
    summary = json.loads(ran.stdout)
    assert ran.code == 0
    body = papers_of(edition_of(tmp_path, summary))[OTHER_FEATURED]["featured"]["note"]["body"]
    assert "[[opsd" not in body
    assert "[[on-policy-self-distillation" in body
    glossary = {term["id"]: term for term in json.loads(cached.read_text())["terms"]}
    assert "opsd" not in glossary
    assert glossary["on-policy-self-distillation"]["def"] == known["def"]
    opsd = next(term for term in earlier if term["id"] == "opsd")
    better = summary["compose"]["statistics"]["better"]
    assert better == [{"id": "on-policy-self-distillation", "old": known["def"], "new": opsd["def"], "from": f"{OTHER_FEATURED}/opsd"}]
    ran = compose(tmp_path, {})
    assert (ran.code, ran.calls) == (0, [])
    assert "[[on-policy-self-distillation" in papers_of(edition_of(tmp_path, json.loads(ran.stdout)))[OTHER_FEATURED]["featured"]["note"]["body"]


def test_an_edition_is_refused_when_a_note_marks_a_term_the_glossary_does_not_hold(tmp_path):
    laid_out(tmp_path)
    older = tmp_path / "data" / "reading" / "runs" / f"date-{DAY}" / "20261217T143030Z"
    rows = [row for row in rows_in(older / "reading" / "notes.jsonl") if row["id"] != "2612.17241"]
    (older / "reading" / "notes.jsonl").write_text(text(rows))
    ran = compose(tmp_path, first_plan())
    assert ran.code == 1
    assert "the interested note of 2612.17241 marks [[attention-sink]], which the glossary does not hold" in ran.stderr


def test_a_day_whose_recall_steps_did_not_record_the_version_they_read_is_refused_before_any_agent(tmp_path):
    laid_out(tmp_path)
    recall = tmp_path / "data" / "recall" / "runs" / f"date-{DAY}"
    for step, run, command in (("main-text", "20261217T031336Z", "axv recall main-text"), ("abstract", "20261217T023543Z", "axv recall run")):
        papers = recall / run / step / "papers.jsonl"
        papers.write_text(text({name: value for name, value in row.items() if name != "version"} for row in rows_in(papers)))
        ran = compose(tmp_path, {})
        assert (ran.code, ran.calls) == (1, [])
        assert f"step of {recall / run} does not record which version of each paper it read" in ran.stderr
        assert ran.stderr.rstrip().endswith(f"run it again with {command}")


def test_compose_takes_no_taste(tmp_path):
    laid_out(tmp_path)
    config = tmp_path / "axv.toml"
    config.write_text(config.read_text() + '\n[compose]\ntaste = "taste.md"\n')
    ran = compose(tmp_path, {})
    assert (ran.code, ran.calls) == (1, [])
    assert "[compose] has no setting taste" in ran.stderr
