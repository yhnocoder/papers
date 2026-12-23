import json
import re
import shutil

from support.edits import rows_changed, rows_in
from support.recalling import cached_at_catalog_version, ran_in, recall, text
from support.running import Terminal, plain
from support.served import Arxiv
from support.upstream import (
    CANDIDATE,
    CHOSEN,
    DAY,
    INTERESTED,
    KEPT,
    KEPT_BY_REVIEW,
    PROMOTED,
    SECOND_STEP,
    UNSURE,
    WANTED,
    judged_run_through_main_text,
    judged_through_main_text,
)

from axv.pipeline.runtime.agents.skills import SKILLS

CURATE_TASTE = SKILLS / "curate" / "taste.md"
RECALL_TASTE = SKILLS / "recall" / "taste.md"


def curate(tmp_path, plan, *arguments, arxiv=None, asked=(DAY,)):
    return recall(tmp_path, {f"curate/{role}": answers for role, answers in plan.items()}, *arguments, asked=asked, command="curate", arxiv=arxiv)


def full_name(result):
    return f"{result.parents[1].parent.name}/{result.parent.name}/{result.name}"


def test_the_candidates_and_the_other_interested_papers_go_to_two_agents_at_once_with_the_main_texts_that_main_text_read(tmp_path):
    main_text = judged_run_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    origin = main_text.result
    shutil.rmtree(tmp_path / "home" / ".cache" / "axv" / "papers")
    arxiv = Arxiv()
    ran = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]}, arxiv=arxiv)
    summary = json.loads(ran.stdout)
    work = tmp_path / summary["work"] / "curate" / "chunks"
    read_from = {row["from"]["main-text"]["run"] for row in rows_in(tmp_path / summary["result"] / "curate" / "inputs.jsonl")}
    assert (ran.code, arxiv.requests, read_from) == (0, [], {full_name(origin)})
    assert sorted(call["chunk"] for call in ran.calls) == ["pick", "review"]
    files = {call["chunk"]: set(call["files"]) for call in ran.calls}
    assert {f"papers/{WANTED}/paper.md", f"papers/{WANTED}/appendix.md"} <= files["review"]
    assert not [name for name in files["review"] if UNSURE in name]
    assert f"papers/{UNSURE}/paper.md" in files["pick"]
    assert not [name for name in files["pick"] if WANTED in name]
    read_before = main_text.work / "main-text" / "chunks" / "01" / "papers" / WANTED / "paper.md"
    assert (work / "review" / "papers" / WANTED / "paper.md").read_bytes() == read_before.read_bytes()
    for call in ran.calls:
        argv = call["argv"]
        assert argv[argv.index("--model") + 1] == "opus"


def test_both_agents_read_the_taste_of_curate_and_neither_the_taste_of_recall_nor_its_values(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    ran = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]})
    work = tmp_path / json.loads(ran.stdout)["work"] / "curate" / "chunks"
    for role in ("review", "pick"):
        skill = work / role / ".skills" / "curate"
        assert (skill / "taste.md").read_text() == CURATE_TASTE.read_text() != RECALL_TASTE.read_text()
        assert not (skill / "taste.py").exists()
        assert not (skill / "featured.md").exists()


def test_the_agent_that_reviews_does_not_see_what_main_text_said_and_the_one_that_picks_does(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    ran = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]})
    work = tmp_path / json.loads(ran.stdout)["work"] / "curate" / "chunks"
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
    ran = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW])], "pick": [text([KEPT])]}, "--expect", "cases.txt")
    summary = json.loads(ran.stdout)
    tiers = {row["id"]: (row["tier"], row["reason"], row["decided_by"], row["why"]) for row in rows_in(tmp_path / summary["curate"]["tiers"])}
    assert ran.code == 0
    assert tiers == {
        WANTED: ("interested", CANDIDATE["reason"], "review", KEPT_BY_REVIEW["why"]),
        UNSURE: ("interested", INTERESTED["reason"], "pick", KEPT["why"]),
    }
    assert summary["expectations"]["as_expected"] == 2
    assert summary["curate"]["statistics"]["counts"]["by_tier"] == {"featured": 0, "interested": 2, "skim": 0, "related": 0, "out": 0}


def test_a_paper_picked_from_interested_is_featured_and_expectations_compare_the_final_tiers(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    (tmp_path / "cases.txt").write_text(f"{WANTED} featured\n{UNSURE} interested\n")
    ran = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW])], "pick": [text([CHOSEN])]}, "--expect", "cases.txt")
    summary = json.loads(ran.stdout)
    missed = [(row["id"], row["expected"], row["tier"], row["judged"]) for row in summary["expectations"]["not_as_expected"]]
    assert missed == [
        (WANTED, "featured", "interested", f"interested · by review · {CANDIDATE['reason']} · model"),
        (UNSURE, "interested", "featured", "featured · by pick · model"),
    ]
    statistics = summary["curate"]["statistics"]
    counts = statistics["counts"]
    assert (counts["candidates"], counts["featured_by_review"], counts["looked_over"], counts["read_by_pick"], counts["featured_by_pick"]) == (1, 0, 1, 1, 1)
    assert [paper["id"] for paper in statistics["featured_papers"]] == [UNSURE]
    shown = ran_in(tmp_path, "curate", DAY, "--resume", summary["run"], stdout=Terminal()).stdout
    flat = "".join(plain(shown).split())
    assert "FinaltiersFeatured1Interested1Skim0Related0Out0" in flat
    assert "Reviewed1Featuredcandidate:0Featured" in flat
    assert "Lookedover1otherInterestedpaper:read1maintext,1Featured" in flat


def test_papers_whose_agent_failed_get_no_final_tier_until_the_run_goes_on(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    broken = text([PROMOTED | {"tier": "noted"}])
    ran = curate(tmp_path, {"review": [broken, broken], "pick": [text([KEPT])]})
    summary = json.loads(ran.stdout)
    assert ran.code == 3
    assert [row["id"] for row in rows_in(tmp_path / summary["curate"]["tiers"])] == [UNSURE]
    assert summary["curate"]["unjudged_papers"] == [WANTED]
    assert f"axv curate --resume curate/date-{DAY}/{summary['run']}\n" in ran.stderr
    ran = curate(tmp_path, {"review": [text([PROMOTED])]}, "--resume", summary["run"])
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["review"])
    assert {row["id"]: row["tier"] for row in rows_in(tmp_path / json.loads(ran.stdout)["curate"]["tiers"])} == {UNSURE: "interested", WANTED: "featured"}


def test_a_main_text_step_that_gave_no_tiers_is_refused_before_any_agent_and_texts_gone_from_its_work_are_obtained_again(tmp_path):
    main_text = judged_run_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    judgments = main_text.result / "main-text" / "judgments.jsonl"
    tiered = judgments.read_text()
    rows_changed(
        judgments,
        lambda row: (
            {("verdict" if name == "tier" else name): ("keep" if name == "tier" else value) for name, value in row.items()}
            if row.get("tier") == "interested"
            else row
        ),
    )
    ran = curate(tmp_path, {})
    assert (ran.code, ran.calls) == (1, [])
    assert "judged before it gave tiers" in ran.stderr
    judgments.write_text(tiered)
    shutil.rmtree(main_text.work / "main-text" / "chunks")
    arxiv = Arxiv()
    ran = curate(tmp_path, {"review": [text([PROMOTED])], "pick": [text([KEPT])]}, arxiv=arxiv)
    assert (ran.code, arxiv.requests) == (0, [])
    assert sorted(call["chunk"] for call in ran.calls) == ["pick", "review"]


def test_curate_without_a_finished_main_text_step_says_how_to_make_one(tmp_path):
    ran = curate(tmp_path, {})
    assert (ran.code, ran.calls) == (1, [])
    assert f"this machine holds no complete result of Main text of {DAY}; make one with axv recall {DAY}, or add --publish" in ran.stderr


def test_a_day_with_nothing_interested_starts_no_agent_and_every_paper_keeps_the_tier_of_main_text(tmp_path):
    related = {name: value for name, value in CANDIDATE.items() if name != "featured_candidate"} | {"tier": "related", "reason": None}
    judged_through_main_text(tmp_path, [SECOND_STEP[UNSURE], related])
    ran = curate(tmp_path, {})
    summary = json.loads(ran.stdout)
    assert (ran.code, ran.calls, summary["complete"]) == (0, [], True)
    assert {row["id"]: row["tier"] for row in rows_in(tmp_path / summary["curate"]["tiers"])} == {UNSURE: "out", WANTED: "related"}


def test_many_candidates_are_reviewed_in_several_chunks_at_once_and_each_keeps_the_review_rules(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED | {"featured_candidate": True}, CANDIDATE])
    reviewed = {"review-1": [text([PROMOTED])], "review-2": [text([KEPT_BY_REVIEW | {"id": UNSURE}])]}
    ran = curate(tmp_path, reviewed, "--chunk-size", "1")
    summary = json.loads(ran.stdout)
    work = tmp_path / summary["work"] / "curate" / "chunks"
    assert (ran.code, sorted(call["chunk"] for call in ran.calls)) == (0, ["review-1", "review-2"])
    rules = [(work / chunk / ".skills" / "curate" / "instructions.md").read_text() for chunk in ("review-1", "review-2")]
    assert rules[0] == rules[1]
    assert rules[0].startswith("# Curate · 复判")
    shared = [(work / chunk / ".skills" / "curate" / "taste.md").read_text() for chunk in ("review-1", "review-2")]
    assert shared == [CURATE_TASTE.read_text()] * 2
    tiers = {row["id"]: (row["tier"], row["decided_by"]) for row in rows_in(tmp_path / summary["result"] / "curate" / "tiers.jsonl")}
    assert tiers == {UNSURE: ("interested", "review"), WANTED: ("featured", "review")}
    counts = summary["curate"]["statistics"]["counts"]
    assert (counts["candidates"], counts["featured_by_review"]) == (2, 1)


def test_only_interested_papers_enter_curate_even_when_an_earlier_main_text_marked_a_related_paper_a_candidate(tmp_path):
    origin = judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    judgments = origin / "main-text" / "judgments.jsonl"
    marked = {"tier": "interested", "reason": "interesting", "featured_candidate": True}
    rows_changed(judgments, lambda row: row | {"tier": "related", "reason": None} if marked.items() <= row.items() else row)
    ran = curate(tmp_path, {"pick": [text([KEPT])]})
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["pick"])
    assert {row["id"]: row["tier"] for row in rows_in(tmp_path / summary["curate"]["tiers"])} == {UNSURE: "interested", WANTED: "related"}
    assert summary["curate"]["statistics"]["counts"]["candidates"] == 0


def test_papers_of_a_day_that_main_text_did_not_put_in_interested_are_refused_with_the_command_that_judges_them_again(tmp_path):
    related = {name: value for name, value in CANDIDATE.items() if name != "featured_candidate"} | {"tier": "related", "reason": None}
    judged_through_main_text(tmp_path, [INTERESTED, related])
    filtered, without_text = "2606.06201", "2606.05489"
    ran = curate(tmp_path, {}, asked=(DAY, UNSURE, WANTED, filtered, without_text))
    assert (ran.code, ran.calls) == (1, [])
    assert f"it put {WANTED} in Related; {filtered} was not judged by it; {without_text} was not judged by it" in ran.stderr
    assert ran.stderr.rstrip().endswith(f"judge them again first with axv recall {DAY} {WANTED} {filtered} {without_text}")
    assert not (tmp_path / "curate").exists()


def test_papers_of_a_day_named_are_judged_again_and_the_run_completes_the_current_result_of_the_day(tmp_path):
    judged_through_main_text(tmp_path, [INTERESTED, CANDIDATE])
    first = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW])], "pick": [text([KEPT])]})
    ran = curate(tmp_path, {"review": [text([PROMOTED])]}, asked=(DAY, WANTED))
    summary = json.loads(ran.stdout)
    result = tmp_path / summary["result"]
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["review"])
    assert json.loads((result / "run.json").read_text())["curate"]["base"] == f"curate/date-{DAY}/{json.loads(first.stdout)['run']}"
    assert {row["id"]: row["tier"] for row in rows_in(result / "curate" / "tiers.jsonl")} == {UNSURE: "interested", WANTED: "featured"}
    assert sorted(row["id"] for row in rows_in(result / "curate" / "inputs.jsonl")) == [UNSURE, WANTED]


def test_papers_outside_any_day_are_each_reviewed_as_a_featured_candidate_from_the_main_text(tmp_path):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    ran = curate(tmp_path, {"review": [text([KEPT_BY_REVIEW | {"id": UNSURE}, PROMOTED])]}, asked=(UNSURE, WANTED))
    summary = json.loads(ran.stdout)
    work = tmp_path / summary["work"] / "curate" / "chunks"
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["review"])
    assert sorted(path.name for path in (work / "review" / "papers").iterdir()) == [UNSURE, WANTED]
    assert {row["id"]: row["tier"] for row in rows_in(tmp_path / summary["curate"]["tiers"])} == {UNSURE: "interested", WANTED: "featured"}
    assert summary["curate"]["statistics"]["counts"]["candidates"] == 2
