import json
import re

from support.configs import merged, written_config
from support.edits import edited, edited_by_pattern, files_in, rows_changed, rows_in
from support.recalling import FIXTURES, SETTINGS, fake_agentrun, ran_in, recall, still_at_work, text
from support.running import Terminal, plain_lines
from support.s3 import FakeS3
from support.served import Arxiv
from support.upstream import DAY, UNSURE, WANTED, curated

from axv.pipeline.runtime.agents.skills import SKILLS

READING_FIXTURES = FIXTURES.parent / "reading"
GLOSSARY = READING_FIXTURES / "glossary.json"
SAVED_FIGURES = FIXTURES.parents[1] / "papers" / f"{WANTED}v1" / "figures"
FIGURE_FILES = ["ODE.svg", "sit_acceleration.svg", "jit_acceleration.svg", "cifar_acceleration.svg"]
SERVED = {f"https://export.arxiv.org/html/{WANTED}v1/{name}": (200, (SAVED_FIGURES / name).read_bytes(), "") for name in FIGURE_FILES}
CITED = [f"https://arxiv.org/html/{WANTED}v1/{name}" for name in FIGURE_FILES]
INTERESTED_NOTE, FEATURED_NOTE = "2612.16928", "2612.16829"


def served():
    return Arxiv(**SERVED).without_anything_under(f"https://export.arxiv.org/html/{UNSURE}v1/")


def written(paper):
    return {name: (READING_FIXTURES / paper / name).read_text() for name in ("note.md", "process.md", "drafts/draft.md", "drafts/reader-report.md")}


def featured_answer():
    files = written(FEATURED_NOTE)
    cited = iter(CITED)
    files["note.md"] = edited_by_pattern(files["note.md"], r"\]\(https://arxiv\.org/html/[^)]+\)", lambda _match: f"]({next(cited)})")
    files |= {f"papers/{WANTED}/figures/{name}.png": "seen" for name in FIGURE_FILES}
    row = json.loads((READING_FIXTURES / FEATURED_NOTE / "judged.jsonl").read_text()) | {"id": WANTED}
    return {"files": files, "judged": text([row])}


def interested_answer():
    files = written(INTERESTED_NOTE)
    files["note.md"] = "\n".join(line for line in files["note.md"].splitlines() if not line.startswith("![")) + "\n"
    row = json.loads((READING_FIXTURES / INTERESTED_NOTE / "judged.jsonl").read_text()) | {"id": UNSURE}
    return {"files": files, "judged": text([row])}


def curated_with_a_glossary(tmp_path):
    origin = curated(tmp_path)
    written_config(tmp_path / "axv.toml", merged(SETTINGS, {"reading": {"glossary": GLOSSARY}}))
    return origin


def reading(tmp_path, plan, *arguments, asked=(DAY,), arxiv=None):
    return recall(tmp_path, {f"reading/{paper}": answers for paper, answers in plan.items()}, *arguments, asked=list(asked), command="reading", arxiv=arxiv)


def test_each_paper_gets_an_agent_of_its_tier_with_the_figures_axv_obtained_and_its_note_is_kept(tmp_path):
    curated_with_a_glossary(tmp_path)
    arxiv = served()
    ran = reading(tmp_path, {WANTED: [featured_answer()], UNSURE: [interested_answer()]}, arxiv=arxiv)
    summary = json.loads(ran.stdout)
    assert ran.code == 0
    models = {call["chunk"]: call["argv"][call["argv"].index("--model") + 1] for call in ran.calls}
    assert models == {WANTED: "opus", UNSURE: "sonnet"}
    assert all("--no-subagents" not in call["argv"] for call in ran.calls)
    work = tmp_path / summary["work"] / "reading" / "chunks"
    for paper, tier in ((WANTED, "featured"), (UNSURE, "interested")):
        assert (work / paper / ".skills" / "reading" / "instructions.md").read_text() == (SKILLS / "reading" / tier / "instructions.md").read_text()
        assert (work / paper / "glossary.json").read_text() == GLOSSARY.read_text()
    listing = (work / WANTED / "papers.md").read_text()
    assert all(f"`{url}`" in listing for url in CITED)
    assert sorted(path.name for path in (work / WANTED / "papers" / WANTED / "figures").glob("*.svg")) == sorted(FIGURE_FILES)
    assert "Left out 15 figures that could not be obtained" in ran.stderr
    notes = {row["id"]: row for row in rows_in(tmp_path / summary["reading"]["notes"])}
    assert {paper: row["tier"] for paper, row in notes.items()} == {UNSURE: "interested", WANTED: "featured"}
    assert [figure["src"] for figure in notes[WANTED]["figures"]] == CITED
    assert notes[UNSURE]["terms"][0]["id"] == "contraction-dimension"
    assert notes[UNSURE]["title"] == written(INTERESTED_NOTE)["note.md"].splitlines()[0].removeprefix("# ")
    kept = tmp_path / summary["result"] / "reading" / "notes" / WANTED
    assert (kept / "note.md").read_text() == featured_answer()["files"]["note.md"]
    assert (kept / "drafts" / "draft.md").is_file()
    assert summary["reading"]["statistics"]["counts"]["by_tier"] == {"featured": 1, "interested": 1}
    arxiv = served()
    ran = reading(tmp_path, {WANTED: [featured_answer()], UNSURE: [interested_answer()]}, arxiv=arxiv)
    assert (ran.code, [url for url in arxiv.requests if WANTED in url]) == (0, [])


def test_ids_narrow_a_day_to_the_papers_named_and_a_paper_curate_put_lower_is_refused(tmp_path):
    origin = curated_with_a_glossary(tmp_path)
    ran = reading(tmp_path, {WANTED: [featured_answer()]}, asked=(DAY, WANTED), arxiv=served())
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, [WANTED])
    assert (summary["date"], summary["ids"], (tmp_path / summary["result"]).parent.name) == (DAY, [WANTED], f"date-{DAY}")
    tiers = origin / "curate" / "tiers.jsonl"
    rows_changed(tiers, lambda row: row | {"tier": "related"} if row["tier"] == "interested" else row)
    ran = reading(tmp_path, {}, asked=(DAY, UNSURE))
    assert (ran.code, ran.calls) == (1, [])
    assert f"put these lower: {UNSURE} (Related)" in ran.stderr


def test_a_note_that_fails_the_check_is_written_again_and_its_attempts_stay_numbered_when_the_run_goes_on(tmp_path):
    curated_with_a_glossary(tmp_path)
    broken = interested_answer()
    broken["files"] = {**broken["files"], "note.md": edited(broken["files"]["note.md"], "[[nvfp4|NVFP4]]", "[[fp4-format|NVFP4]]")}
    plan = {WANTED: [featured_answer()], UNSURE: [broken, broken]}
    ran = reading(tmp_path, plan, "--interested-model", "haiku", arxiv=served())
    first = json.loads(ran.stdout)
    assert ran.code == 3
    assert "[[fp4-format]]" in first["reading"]["attempts"][UNSURE][0]["problems"][0]
    ran = reading(tmp_path, {UNSURE: [interested_answer()]}, "--resume", first["run"])
    summary = json.loads(ran.stdout)["reading"]
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, [UNSURE])
    assert ran.calls[0]["argv"][ran.calls[0]["argv"].index("--model") + 1] == "haiku"
    assert [(each["number"], each["passed"]) for each in summary["attempts"][UNSURE]] == [(1, False), (2, False), (3, True)]
    described = json.loads((tmp_path / first["result"] / "run.json").read_text())
    assert (described["reading"]["interested_model"], described["reading"]["featured_model"], "model" in described) == ("haiku", "opus", False)


def test_on_a_terminal_reading_sums_up_the_notes_of_each_tier_with_their_figures_terms_and_titles(tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "300")
    curated_with_a_glossary(tmp_path)
    answered = {WANTED: featured_answer(), UNSURE: interested_answer()}
    fake_agentrun(tmp_path, {f"reading/{paper}": [answer] for paper, answer in answered.items()})
    ran = ran_in(tmp_path, "reading", DAY, "--concurrency", "1", arxiv=served(), stdout=Terminal())
    lines = plain_lines(ran.stdout)
    notes = {paper: answer["files"]["note.md"] for paper, answer in answered.items()}
    figures = {paper: re.findall(r"^!\[[^\]]*\]\(([^)]+)\)", note, re.MULTILINE) for paper, note in notes.items()}
    drawn = sum(not src.startswith("https://") for srcs in figures.values() for src in srcs)
    terms = sum(len(json.loads(answer["judged"])["terms"]) for answer in answered.values())
    assert ran.code == 0
    assert not ran.stdout.lstrip().startswith("{")
    assert {"Featured 1", "Interested 1"} <= set(lines)
    assert any(line.startswith(f"{sum(map(len, figures.values()))} figures, {drawn} drawn;") and line.endswith(f"; {terms} new terms") for line in lines)
    for paper, label in ((WANTED, "Featured"), (UNSURE, "Interested")):
        title = notes[paper].splitlines()[0].removeprefix("# ")
        [row] = [line for line in lines if line.startswith(f"{paper} ")]
        assert row.startswith(f"{paper} {title} {label}, length ")
        assert row.endswith(f", {len(figures[paper])} figures")
    [work] = (tmp_path / "reading" / "work").glob("*/*")
    with still_at_work(work):
        shown = ran_in(tmp_path, "status", f"reading/{work.parent.name}/{work.name}", stdout=Terminal()).stdout
    assert "1 Featured, 1 Interested notes" in plain_lines(shown)


def test_a_day_read_again_for_one_paper_is_a_whole_result_that_keeps_the_other_notes_and_names_the_result_it_started_from(tmp_path):
    curated_with_a_glossary(tmp_path)
    ran = reading(tmp_path, {WANTED: [featured_answer()], UNSURE: [interested_answer()]}, arxiv=served())
    first = tmp_path / json.loads(ran.stdout)["result"]
    assert ran.code == 0
    again = featured_answer()
    again["files"]["note.md"] = edited(again["files"]["note.md"], "\n", "\n\n补一句。\n", 1)
    ran = reading(tmp_path, {WANTED: [again]}, asked=(DAY, WANTED), arxiv=served())
    summary = json.loads(ran.stdout)
    redone = tmp_path / summary["result"]
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, [WANTED])
    assert json.loads((redone / "run.json").read_text())["reading"]["base"] == f"reading/date-{DAY}/{first.name}"
    notes = {row["id"]: row for row in rows_in(redone / "reading" / "notes.jsonl")}
    assert notes[UNSURE] == next(row for row in rows_in(first / "reading" / "notes.jsonl") if row["id"] == UNSURE)
    assert (redone / "reading" / "notes" / WANTED / "note.md").read_text() == again["files"]["note.md"]
    assert files_in(redone / "reading" / "notes" / UNSURE) == files_in(first / "reading" / "notes" / UNSURE)
    assert sorted(row["id"] for row in rows_in(redone / "reading" / "papers.jsonl")) == sorted([UNSURE, WANTED])
    ran = reading(tmp_path, {WANTED: [featured_answer()]}, asked=(DAY, WANTED), arxiv=served())
    assert json.loads((tmp_path / json.loads(ran.stdout)["result"] / "run.json").read_text())["reading"]["base"] == f"reading/date-{DAY}/{redone.name}"


def test_without_a_glossary_on_this_machine_a_run_without_publish_says_where_it_comes_from(tmp_path):
    curated(tmp_path)
    ran = reading(tmp_path, {}, arxiv=served())
    glossary = tmp_path / "home" / ".cache" / "axv" / "glossary.json"
    assert (ran.code, ran.calls) == (1, [])
    assert f"this machine holds no glossary at {glossary}; it comes from the bucket when the run has --publish, or name one with --glossary" in ran.stderr


def test_with_publish_the_glossary_of_the_bucket_is_brought_to_the_cache_and_read_and_the_curate_result_comes_from_the_bucket(tmp_path):
    curated(tmp_path)
    written_config(tmp_path / "axv.toml", merged(SETTINGS, {"pipeline": {"remote": {"pool": "dailypapers-pool", "translations": "dailypapers-zh"}}}))
    with FakeS3() as s3:
        s3.put("dailypapers-pool", "glossary.json", GLOSSARY.read_bytes())
        published = ran_in(tmp_path, "publish", DAY, variables=s3.variables())
        assert published.code == 0, published.stderr
        fake_agentrun(tmp_path, {f"reading/{paper}": answers for paper, answers in {WANTED: [featured_answer()], UNSURE: [interested_answer()]}.items()})
        ran = ran_in(tmp_path, "reading", DAY, "--publish", "--concurrency", "1", arxiv=served(), variables=s3.variables())
        summary = json.loads(ran.stdout)
        assert ran.code == 0, ran.stderr
        assert f"runs/{DAY}/reading/summary.json" in s3.keys("dailypapers-pool")
        fake_agentrun(tmp_path, {f"reading/{WANTED}": [featured_answer()]})
        before = len(s3.requests)
        again = ran_in(tmp_path, "reading", DAY, WANTED, "--publish", arxiv=served(), variables=s3.variables())
        assert again.code == 0, again.stderr
    pulled = [request["path"] for request in s3.requests[before:] if request["method"] == "GET" and f"/runs/{DAY}/reading/notes" in request["path"]]
    assert pulled
    assert sorted(pulled) == sorted(dict.fromkeys(pulled))
    assert (tmp_path / "home" / ".cache" / "axv" / "glossary.json").read_bytes() == GLOSSARY.read_bytes()
    assert (tmp_path / summary["work"] / "reading" / "chunks" / WANTED / "glossary.json").read_bytes() == GLOSSARY.read_bytes()


def test_with_publish_and_no_glossary_in_the_bucket_either_the_message_does_not_send_the_reader_to_the_bucket(tmp_path):
    curated(tmp_path)
    written_config(tmp_path / "axv.toml", merged(SETTINGS, {"pipeline": {"remote": {"pool": "dailypapers-pool", "translations": "dailypapers-zh"}}}))
    with FakeS3() as s3:
        assert ran_in(tmp_path, "publish", DAY, variables=s3.variables()).code == 0
        ran = ran_in(tmp_path, "reading", DAY, "--publish", "--dry-run", arxiv=served(), variables=s3.variables())
    assert ran.code == 1
    assert "axv: neither this machine nor the bucket holds the glossary; name one with --glossary" in ran.stderr


def test_papers_outside_any_day_are_read_with_the_tier_given_by_as_which_a_day_does_not_take(tmp_path):
    curated_with_a_glossary(tmp_path)
    ran = reading(tmp_path, {}, asked=(UNSURE,))
    assert (ran.code, ran.calls) == (2, [])
    assert "give it with --as featured or --as interested" in ran.stderr
    ran = reading(tmp_path, {}, "--as", "featured", arxiv=served())
    assert (ran.code, ran.calls) == (2, [])
    assert "--as gives the tier of papers outside any day" in ran.stderr
    ran = reading(tmp_path, {UNSURE: [interested_answer()]}, "--as", "interested", asked=(UNSURE,), arxiv=served())
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, [UNSURE]), ran.stderr
    assert (summary["tier"], (tmp_path / summary["result"]).parent.name.startswith("papers-")) == ("interested", True)
    assert [row["tier"] for row in rows_in(tmp_path / summary["reading"]["notes"])] == ["interested"]
