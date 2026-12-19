import json
import re
import shutil
from pathlib import Path

from support.recalling import FIXTURES, Terminal, cached_at_catalog_version, environment, made_once, recall, text
from support.served import Arxiv

from axv.cli import main
from axv.pipeline.runtime.agents.skills import SKILLS

TWO_STEPS = FIXTURES / "two-steps"
CURATE_FIXTURES = FIXTURES.parent / "curate"
FIRST_STEP = {row["id"]: row for row in map(json.loads, (TWO_STEPS / "abstract.judged.jsonl").read_text().splitlines())}
SECOND_STEP = {row["id"]: row for row in map(json.loads, (TWO_STEPS / "main-text.judged.jsonl").read_text().splitlines())}
REVIEWED = [json.loads(line) for line in (CURATE_FIXTURES / "review" / "judged.jsonl").read_text().splitlines()]
PICKED = [json.loads(line) for line in (CURATE_FIXTURES / "pick" / "judged.jsonl").read_text().splitlines()]
UNSURE, WANTED = "2606.05769", "2606.06477"
CURATE_TASTE = SKILLS / "curate" / "taste.md"
RECALL_TASTE = SKILLS / "recall" / "taste.md"
CANDIDATE = SECOND_STEP[WANTED]
INTERESTED = SECOND_STEP[UNSURE] | {"tier": "interested", "reason": "solid", "featured_candidate": False}
KEPT_BY_REVIEW = next(row for row in REVIEWED if row["tier"] == "interested") | {"id": WANTED}
PROMOTED = next(row for row in REVIEWED if row["tier"] == "featured") | {"id": WANTED}
KEPT = next(row for row in PICKED if row["tier"] == "interested") | {"id": UNSURE}
CHOSEN = next(row for row in PICKED if row["tier"] == "featured") | {"id": UNSURE}


def judged_through_main_text(tmp_path, rows):
    def judge(folder):
        cached_at_catalog_version(folder, UNSURE, WANTED)
        plan = {"abstract/01": [text([FIRST_STEP[UNSURE], FIRST_STEP[WANTED]])], "main-text/01": [text(rows)]}
        code, stdout, _stderr, _calls = recall(folder, plan, asked=[UNSURE, WANTED], command="run")
        assert code == 0
        return Path(json.loads(stdout)["result"])

    return made_once(tmp_path, f"main text {text(rows)}", judge)


def curated(tmp_path):
    def promote(folder):
        judged_through_main_text(folder, [INTERESTED, CANDIDATE])
        answers = {"curate/review": [text([PROMOTED])], "curate/pick": [text([KEPT])]}
        code, stdout, _stderr, _calls = recall(folder, answers, asked=[UNSURE, WANTED], command="curate")
        assert code == 0
        return Path(json.loads(stdout)["result"])

    return made_once(tmp_path, "curated", promote)


def curate(tmp_path, plan, *arguments, arxiv=None):
    return recall(tmp_path, {f"curate/{role}": answers for role, answers in plan.items()}, *arguments, asked=[UNSURE, WANTED], command="curate", arxiv=arxiv)


def rows_of(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_the_candidates_and_the_other_interested_papers_go_to_two_agents_at_once_with_the_main_texts_that_main_text_read(tmp_path):
    origin = judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    shutil.rmtree(tmp_path / "home" / ".cache" / "axv" / "papers")
    arxiv = Arxiv()
    code, stdout, _stderr, calls = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]}, arxiv=arxiv)
    summary = json.loads(stdout)
    work = Path(summary["work"]) / "curate" / "chunks"
    assert (code, arxiv.requests, summary["from"]) == (0, [], str(origin))
    assert sorted(call["chunk"] for call in calls) == ["pick", "review"]
    files = {call["chunk"]: set(call["files"]) for call in calls}
    assert {f"papers/{WANTED}/paper.md", f"papers/{WANTED}/appendix.md"} <= files["review"]
    assert not [name for name in files["review"] if UNSURE in name]
    assert f"papers/{UNSURE}/paper.md" in files["pick"]
    assert not [name for name in files["pick"] if WANTED in name]
    read_before = Path(str(origin).replace("/runs/", "/work/")) / "main-text" / "chunks" / "01" / "papers" / WANTED / "paper.md"
    assert (work / "review" / "papers" / WANTED / "paper.md").read_bytes() == read_before.read_bytes()
    for call in calls:
        argv = call["argv"]
        assert argv[argv.index("--model") + 1] == "opus"


def test_both_agents_read_the_taste_of_curate_and_neither_the_taste_of_recall_nor_its_values(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    _code, stdout, _stderr, _calls = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]})
    work = Path(json.loads(stdout)["work"]) / "curate" / "chunks"
    for role in ("review", "pick"):
        skill = work / role / ".skills" / "curate"
        assert (skill / "taste.md").read_text() == CURATE_TASTE.read_text() != RECALL_TASTE.read_text()
        assert not (skill / "taste.py").exists()
        assert not (skill / "featured.md").exists()


def test_the_agent_that_reviews_does_not_see_what_main_text_said_and_the_one_that_picks_does(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    _code, stdout, _stderr, _calls = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]})
    work = Path(json.loads(stdout)["work"]) / "curate" / "chunks"
    reviewing = "".join(path.read_text() for path in (work / "review").glob("papers.*"))
    assert CANDIDATE["why"] not in reviewing
    assert CANDIDATE["summary"] not in reviewing
    assert not re.search(r'"(tier|why|summary|featured_candidate)"', reviewing)
    picking = (work / "pick" / "papers.md").read_text()
    assert INTERESTED["summary"] in picking
    assert INTERESTED["why"] in picking
    assert "Interleaved Latent Visual Reasoning" in picking
    assert f"进 Interested 凭的那一条：`{INTERESTED['reason']}`" in picking
    assert "上一步写的理由" not in reviewing


def test_a_paper_that_curate_does_not_make_featured_keeps_the_tier_and_reason_of_main_text_with_the_why_of_curate(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    (tmp_path / "cases.txt").write_text(f"{WANTED} interested\n{UNSURE} interested+\n")
    code, stdout, _stderr, _calls = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW])], "pick": [text([KEPT])]}, "--expect", "cases.txt")
    summary = json.loads(stdout)
    tiers = {row["id"]: (row["tier"], row["reason"], row["decided_by"], row["why"]) for row in rows_of(Path(summary["curate"]["tiers"]))}
    assert code == 0
    assert tiers == {
        WANTED: ("interested", CANDIDATE["reason"], "review", KEPT_BY_REVIEW["why"]),
        UNSURE: ("interested", INTERESTED["reason"], "pick", KEPT["why"]),
    }
    assert summary["expectations"]["as_expected"] == 2
    assert summary["curate"]["statistics"]["counts"]["by_tier"] == {"featured": 0, "interested": 2, "related": 0, "out": 0}


def test_a_paper_picked_from_interested_is_featured_and_expectations_compare_the_final_tiers(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    (tmp_path / "cases.txt").write_text(f"{WANTED} featured\n{UNSURE} interested\n")
    _code, stdout, _stderr, _calls = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW])], "pick": [text([CHOSEN])]}, "--expect", "cases.txt")
    summary = json.loads(stdout)
    missed = [(row["id"], row["expected"], row["tier"], row["judged"]) for row in summary["expectations"]["not_as_expected"]]
    assert missed == [
        (WANTED, "featured", "interested", f"interested · by review · {CANDIDATE['reason']} · model"),
        (UNSURE, "interested", "featured", "featured · by pick · model"),
    ]
    statistics = summary["curate"]["statistics"]
    counts = statistics["counts"]
    assert (counts["candidates"], counts["featured_by_review"], counts["looked_over"], counts["read_by_pick"], counts["featured_by_pick"]) == (1, 0, 1, 1, 1)
    assert [paper["id"] for paper in statistics["featured_papers"]] == [UNSURE]
    terminal = Terminal()
    main(["curate", UNSURE, WANTED, "--resume", summary["run"]], environment(tmp_path, stdout=terminal))
    flat = "".join(re.sub(r"\x1b\[[0-9;]*m", "", terminal.getvalue()).split())
    assert "FinaltiersFeatured1Interested1Related0Out0" in flat
    assert "Reviewed1Featuredcandidate:0Featured" in flat
    assert "Lookedover1otherInterestedpaper:read1maintext,1Featured" in flat


def test_papers_whose_agent_failed_get_no_final_tier_until_the_run_goes_on(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    broken = text([PROMOTED | {"tier": "noted"}])
    code, stdout, stderr, _calls = curate(tmp_path, {"review": [broken, broken], "pick": [text([KEPT])]})
    summary = json.loads(stdout)
    assert code == 3
    assert [row["id"] for row in rows_of(Path(summary["curate"]["tiers"]))] == [UNSURE]
    assert summary["curate"]["unjudged_papers"] == [WANTED]
    assert f"--resume {summary['run']}" in stderr
    code, stdout, _stderr, calls = curate(tmp_path, {"review": [text([PROMOTED])]}, "--resume", summary["run"])
    assert (code, [call["chunk"] for call in calls]) == (0, ["review"])
    assert {row["id"]: row["tier"] for row in rows_of(Path(json.loads(stdout)["curate"]["tiers"]))} == {UNSURE: "interested", WANTED: "featured"}


def test_a_main_text_step_whose_texts_are_gone_or_that_gave_no_tiers_is_refused_before_any_agent(tmp_path):
    origin = judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    judgments = origin / "main-text" / "judgments.jsonl"
    tiered = judgments.read_text()
    judgments.write_text(tiered.replace('"tier": "interested"', '"verdict": "keep"'))
    code, _stdout, stderr, calls = curate(tmp_path, {})
    assert (code, calls) == (1, [])
    assert "judged before it gave tiers" in stderr
    judgments.write_text(tiered)
    shutil.rmtree(Path(str(origin).replace("/runs/", "/work/")) / "main-text" / "chunks")
    code, _stdout, stderr, calls = curate(tmp_path, {})
    assert (code, calls) == (1, [])
    assert "the main texts that Main text read are gone" in stderr


def test_curate_without_a_finished_main_text_step_says_how_to_make_one(tmp_path):
    code, _stdout, stderr, calls = curate(tmp_path, {})
    assert (code, calls) == (1, [])
    assert f"has a Main text step that judged every paper; make one with axv recall run {UNSURE} {WANTED}" in stderr


def test_a_day_with_nothing_interested_starts_no_agent_and_every_paper_keeps_the_tier_of_main_text(tmp_path):
    related = {name: value for name, value in CANDIDATE.items() if name != "featured_candidate"} | {"tier": "related", "reason": None}
    judged_through_main_text(tmp_path, [SECOND_STEP[UNSURE], related])
    code, stdout, _stderr, calls = curate(tmp_path, {})
    summary = json.loads(stdout)
    assert (code, calls, summary["complete"]) == (0, [], True)
    assert {row["id"]: row["tier"] for row in rows_of(Path(summary["curate"]["tiers"]))} == {UNSURE: "out", WANTED: "related"}


def test_many_candidates_are_reviewed_in_several_chunks_at_once_and_each_keeps_the_review_rules(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED | {"featured_candidate": True}, CANDIDATE])
    reviewed = {"review-1": [text([KEPT_BY_REVIEW | {"id": UNSURE}])], "review-2": [text([PROMOTED])]}
    code, stdout, _stderr, calls = curate(tmp_path, reviewed, "--chunk-size", "1")
    summary = json.loads(stdout)
    work = Path(summary["work"]) / "curate" / "chunks"
    assert (code, sorted(call["chunk"] for call in calls)) == (0, ["review-1", "review-2"])
    rules = [(work / chunk / ".skills" / "curate" / "instructions.md").read_text() for chunk in ("review-1", "review-2")]
    assert rules[0] == rules[1]
    assert rules[0].startswith("# Curate · 复判")
    shared = [(work / chunk / ".skills" / "curate" / "taste.md").read_text() for chunk in ("review-1", "review-2")]
    assert shared == [CURATE_TASTE.read_text()] * 2
    tiers = {row["id"]: (row["tier"], row["decided_by"]) for row in rows_of(Path(summary["result"]) / "curate" / "tiers.jsonl")}
    assert tiers == {UNSURE: ("interested", "review"), WANTED: ("featured", "review")}
    counts = summary["curate"]["statistics"]["counts"]
    assert (counts["candidates"], counts["featured_by_review"]) == (2, 1)


def test_only_interested_papers_enter_curate_even_when_an_earlier_main_text_marked_a_related_paper_a_candidate(tmp_path):
    origin = judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    judgments = origin / "main-text" / "judgments.jsonl"
    marked = '"tier": "interested", "reason": "interesting", "featured_candidate": true'
    judgments.write_text(judgments.read_text().replace(marked, '"tier": "related", "reason": null, "featured_candidate": true'))
    code, stdout, _stderr, calls = curate(tmp_path, {"pick": [text([KEPT])]})
    summary = json.loads(stdout)
    assert (code, [call["chunk"] for call in calls]) == (0, ["pick"])
    assert {row["id"]: row["tier"] for row in rows_of(Path(summary["curate"]["tiers"]))} == {UNSURE: "interested", WANTED: "related"}
    assert summary["curate"]["statistics"]["counts"]["candidates"] == 0


def test_papers_that_abstract_filtered_out_are_skipped_with_a_word_and_a_paper_without_a_main_text_is_refused_by_name(tmp_path):
    day = {row["id"]: row for row in map(json.loads, (FIXTURES / "batch-2026-06-04.judged.jsonl").read_text().splitlines())}
    without_text, filtered = "2606.05489", "2606.06201"
    asked = [UNSURE, WANTED, without_text, filtered]
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    plan = {
        "abstract/01": [text([FIRST_STEP[UNSURE], FIRST_STEP[WANTED], FIRST_STEP[without_text], day[filtered]])],
        "main-text/01": [text([INTERESTED, CANDIDATE])],
    }
    code, stdout, _stderr, _calls = recall(tmp_path, plan, asked=asked, command="run", arxiv=Arxiv().without(f"{without_text}v1"))
    origin = json.loads(stdout)["result"]
    assert code == 0
    plan = {"curate/review": [text([PROMOTED])], "curate/pick": [text([KEPT])]}
    code, stdout, stderr, calls = recall(tmp_path, plan, "--from", origin, asked=[UNSURE, WANTED, filtered], command="curate")
    assert (code, sorted(call["chunk"] for call in calls)) == (0, ["pick", "review"])
    assert f"Skipped, because Abstract filtered them out and so they are not in scope: {filtered} (field)" in stderr
    assert [row["id"] for row in rows_of(Path(json.loads(stdout)["curate"]["tiers"]))] == [UNSURE, WANTED]
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--from", origin, asked=asked, command="curate")
    assert (code, calls) == (1, [])
    assert f"did not judge 1 of the papers asked: {without_text} had no main text (" in stderr
