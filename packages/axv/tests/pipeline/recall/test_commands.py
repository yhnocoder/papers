import hashlib
import json
import re
import shutil
from pathlib import Path

from support.edits import rows_in
from support.recalling import FIXTURES, REJECTED, cached, cached_at_catalog_version, ran_in, recall, text
from support.running import Terminal, plain
from support.served import HTML, PDFS, Arxiv
from support.upstream import FIRST_STEP, SECOND_STEP, UNSURE, WANTED

PDF_ROW = json.loads((FIXTURES / "main-text-chunk" / "judged.jsonl").read_text().splitlines()[0])
DAY = rows_in(FIXTURES / "batch-2026-06-05.judged.jsonl")
UNCACHED = "2606.05489"
LETTING_IN = ("2606.05489v1", "2606.05769v2", "2606.06477v1", "2606.05817v1", "2606.06492v2", "2606.05342v2")
FIRST = {"abstract/01": [text([FIRST_STEP[UNSURE], FIRST_STEP[WANTED]])]}
SECOND = text([SECOND_STEP[UNSURE], SECOND_STEP[WANTED]])
BROKEN_SECOND = text([rows_in(FIXTURES / "main-text-chunk" / "judged.jsonl")[1], SECOND_STEP[WANTED]])


def two_steps(tmp_path, plan, *arguments, arxiv=None):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    return recall(tmp_path, plan, *arguments, asked=[UNSURE, WANTED], command="run", arxiv=arxiv)


def folders(tmp_path, stdout, step):
    summary = json.loads(stdout)
    return tmp_path / summary["result"] / step, tmp_path / summary["work"] / step


def test_a_run_reads_the_main_text_of_the_papers_let_in_without_a_question_or_the_judgment(tmp_path):
    arxiv = Arxiv()
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]}, arxiv=arxiv)
    summary = json.loads(ran.stdout)
    _result, work = folders(tmp_path, ran.stdout, "main-text")
    assert (ran.code, [call["step"] for call in ran.calls], arxiv.requests) == (0, ["abstract", "main-text"], [])
    reading = set(ran.calls[1]["files"])
    assert {f"papers/{UNSURE}/paper.md", f"papers/{UNSURE}/appendix.md", f"papers/{WANTED}/paper.md", "papers.md", "papers.jsonl"} <= reading
    assert not [name for name in reading if "references" in name]
    given = rows_in(work / "chunks" / "01" / "papers.jsonl")
    assert [(paper["id"], paper["question"]) for paper in given] == [(UNSURE, None), (WANTED, None)]
    chunk = work / "chunks" / "01"
    listing = (chunk / "papers.md").read_text()
    for paper in given:
        body = (chunk / "papers" / paper["id"] / "paper.md").read_text().splitlines()
        section = listing.split(f". {paper['id']}\n", 1)[1].split("\n## ", 1)[0]
        headings = re.findall(r"^(\d+) (#+ .+)$", section, re.MULTILINE)
        assert headings
        for number, heading in headings:
            assert body[int(number) - 1].startswith(heading)
    given_files = [
        path for path in work.rglob("*") if path.is_file() and ".skills" not in path.parts and path.name != "judged.jsonl" and "logs" not in path.parts
    ]
    written = "".join(path.read_text() for path in given_files if path.suffix in {".md", ".jsonl"})
    for row in FIRST_STEP.values():
        assert row["why"] not in written
        assert row["summary"] not in written
    assert not re.search(r'"(interest|why|summary|directions)"', written)
    statistics = summary["main-text"]["statistics"]
    assert statistics["counts"]["by_tier"] == {"interested": 1, "skim": 0, "related": 0, "out": 1}
    assert [(paper["summary"], paper["why"]) for paper in statistics["interested_papers"]] == [(SECOND_STEP[WANTED]["summary"], SECOND_STEP[WANTED]["why"])]


def test_a_paper_converted_from_a_pdf_is_read_with_the_note_that_its_appendix_and_references_are_at_its_end(tmp_path):
    cached(tmp_path, "2606.06201v1")
    ran = recall(tmp_path, {"main-text/01": [text([PDF_ROW])]}, asked=["2606.06201"], command="main-text")
    _result, work = folders(tmp_path, ran.stdout, "main-text")
    chunk = work / "chunks" / "01"
    assert ran.code == 0
    assert "papers/2606.06201/appendix.md" not in ran.calls[0]["files"]
    assert "这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾" in (chunk / "papers.md").read_text()
    assert "References" in (chunk / "papers" / "2606.06201" / "paper.md").read_text()


def test_a_paper_whose_main_text_cannot_be_obtained_is_named_and_left_unjudged(tmp_path):
    cached(tmp_path, f"{WANTED}v1")
    arxiv = Arxiv().without(f"{UNCACHED}v1")
    plan = {"main-text/01": [text([SECOND_STEP[WANTED]])]}
    ran = recall(tmp_path, plan, asked=[UNCACHED, WANTED], command="main-text", arxiv=arxiv)
    _result, work = folders(tmp_path, ran.stdout, "main-text")
    statistics = json.loads(ran.stdout)["main-text"]["statistics"]
    assert (ran.code, len(ran.calls)) == (0, 1)
    assert arxiv.requests == [HTML + f"{UNCACHED}v1", PDFS + f"{UNCACHED}v1"]
    assert [paper["id"] for paper in rows_in(work / "chunks" / "01" / "papers.jsonl")] == [WANTED]
    assert [paper["id"] for paper in statistics["without_text"]] == [UNCACHED]
    assert f"No main text, so not judged: {UNCACHED}" in ran.stderr


def test_a_refusal_while_obtaining_main_texts_stops_the_step_before_any_agent_and_asks_nothing_more(tmp_path):
    arxiv = Arxiv(**{HTML + f"{UNCACHED}v1": 429})
    ran = recall(tmp_path, {}, asked=[UNCACHED, UNSURE], command="main-text", arxiv=arxiv)
    assert (ran.code, ran.calls, arxiv.requests) == (1, [], [HTML + f"{UNCACHED}v1"])
    assert f"{HTML}{UNCACHED}v1" in ran.stderr


def test_one_agent_reads_no_more_main_text_than_a_chunk_holds(tmp_path):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    plan = {"main-text/01": [text([SECOND_STEP[UNSURE]])], "main-text/02": [text([SECOND_STEP[WANTED]])]}
    ran = recall(tmp_path, plan, "--main-text-chunk-chars", "50000", asked=[UNSURE, WANTED], command="main-text")
    assert (ran.code, [call["chunk"] for call in ran.calls]) == (0, ["01", "02"])


def test_an_answer_without_a_question_fails_the_check(tmp_path):
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [BROKEN_SECOND, SECOND]})
    attempts = json.loads(ran.stdout)["main-text"]["attempts"]["01"]
    assert (ran.code, len(ran.calls)) == (0, 3)
    assert ["没有摘要筛选的问题" in problem for problem in attempts[0]["problems"]] == [True]


def test_a_run_whose_main_text_step_failed_goes_on_with_it_when_resumed_and_does_not_judge_the_abstracts_again(tmp_path):
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [BROKEN_SECOND, BROKEN_SECOND]})
    name = json.loads(ran.stdout)["run"]
    label = Path(json.loads(ran.stdout)["result"]).parent.name
    assert ran.code == 3
    assert "in its Main text step" in ran.stderr
    assert f"axv recall --resume recall/{label}/{name}\n" in ran.stderr
    ran = two_steps(tmp_path, {"main-text/01": [SECOND]}, "--resume", name)
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["step"] for call in ran.calls]) == (0, ["main-text"])
    assert (summary["complete"], summary["main-text"]["judged_by_attempt"]) == (True, {"01": 3})


def test_the_main_text_step_does_not_start_while_the_abstract_step_is_unfinished(tmp_path):
    ran = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    summary = json.loads(ran.stdout)
    assert (ran.code, [call["step"] for call in ran.calls]) == (1, ["abstract"])
    assert summary["main-text"]["ended"] == "not_started"
    assert not folders(tmp_path, ran.stdout, "main-text")[1].exists()
    assert "in its Abstract step" in ran.stderr


def test_a_run_goes_on_with_the_steps_it_was_started_with(tmp_path):
    ran = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    name = json.loads(ran.stdout)["run"]
    ran = recall(tmp_path, {}, "--resume", name, asked=[], command="abstract")
    assert (ran.code, ran.calls) == (2, [])
    assert "runs the steps abstract, main-text; leave --step out to go on with it" in ran.stderr


def test_the_expectations_of_a_run_are_compared_with_where_each_paper_ends(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} related+\n{WANTED} related+\n")
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]}, "--expect", "cases.txt")
    compared = json.loads(ran.stdout)["expectations"]
    [missed] = compared["not_as_expected"]
    assert (compared["as_expected"], missed["id"], missed["step"], missed["judged"]) == (1, UNSURE, "main-text", "out · generality · model")
    assert missed["note"] == SECOND_STEP[UNSURE]["answer"]


def test_a_paper_the_taste_cannot_judge_is_related_but_listed_apart_from_the_papers_judged_related(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} related\n{WANTED} related+\n")
    undecided = SECOND_STEP[UNSURE] | {"tier": "related", "reason": "unclear"}
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [text([undecided, SECOND_STEP[WANTED]])]}, "--expect", "cases.txt")
    summary = json.loads(ran.stdout)
    statistics = summary["main-text"]["statistics"]
    assert summary["expectations"]["as_expected"] == 2
    counts = statistics["counts"]
    assert (counts["judged"], counts["by_tier"]) == (2, {"interested": 1, "skim": 0, "related": 1, "out": 0})
    assert counts["out_by_reason"] == {}
    assert ([paper["id"] for paper in statistics["cannot_judge"]], [paper["id"] for paper in statistics["interested_papers"]]) == ([UNSURE], [WANTED])


def test_skim_counts_toward_the_feed_but_does_not_enter_curate(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} skim+\n{WANTED} skim+\n")
    skim = SECOND_STEP[UNSURE] | {"tier": "skim", "reason": None}
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [text([skim, SECOND_STEP[WANTED]])]}, "--expect", "cases.txt")
    summary = json.loads(ran.stdout)
    stats = summary["main-text"]["statistics"]
    assert summary["expectations"]["as_expected"] == 2
    assert stats["counts"]["by_tier"]["skim"] == 1
    assert [row["id"] for row in stats["interested_papers"]] == [WANTED]


def test_expecting_a_tier_or_a_tier_and_above_tells_each_tier_apart(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} interested+\n{WANTED} related\n")
    weak = SECOND_STEP[UNSURE] | {"tier": "related", "reason": None}
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [text([weak, SECOND_STEP[WANTED]])]}, "--expect", "cases.txt")
    compared = json.loads(ran.stdout)["expectations"]
    assert compared["as_expected"] == 0
    missed = [(row["id"], row["expected"], row["tier"]) for row in compared["not_as_expected"]]
    assert missed == [(UNSURE, "interested+", "related"), (WANTED, "related", "interested")]
    terminal = ran_in(tmp_path, "recall", UNSURE, WANTED, "--resume", json.loads(ran.stdout)["run"], "--expect", "cases.txt", stdout=Terminal())
    shown = " ".join(plain(terminal.stdout).split())
    assert "expected interested+, judged related · model" in shown
    assert "expected related, judged interested · model" in shown


def test_main_text_of_a_day_reads_the_papers_let_in_by_the_latest_run_that_judged_every_abstract(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    ran = recall(tmp_path, plan, asked=["2026-06-05"])
    finished = tmp_path / json.loads(ran.stdout)["result"]
    assert ran.code == 0
    ran = recall(tmp_path, {"abstract/01": [REJECTED]}, asked=["2026-06-05"])
    assert ran.code == 1
    ran = recall(tmp_path, {}, asked=["2026-06-05"], command="main-text", arxiv=Arxiv().without(*LETTING_IN))
    summary = json.loads(ran.stdout)
    result, _work = folders(tmp_path, ran.stdout, "main-text")
    read_from = {row["from"]["abstract"]["run"] for row in rows_in(result / "inputs.jsonl")}
    assert (ran.code, ran.calls, read_from) == (0, [], {f"recall/{finished.parent.name}/{finished.name}"})
    letting_in = [row["id"] for row in DAY if row["interest"] in ("beyond", "cannot_judge")]
    assert [paper["id"] for paper in rows_in(result / "papers.jsonl")] == letting_in
    assert [paper["id"] for paper in summary["main-text"]["statistics"]["without_text"]] == letting_in


def test_resume_names_the_run_as_it_was_printed_without_its_stage_by_its_time_alone_or_by_its_folder(tmp_path):
    ran = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    stopped = tmp_path / json.loads(ran.stdout)["result"]
    printed = f"recall/{stopped.parent.name}/{stopped.name}"
    assert f"axv recall --resume {printed}" in ran.stderr
    for given in (printed, f"{stopped.parent.name}/{stopped.name}", stopped.name, str(stopped), str(stopped.relative_to(tmp_path))):
        ran = recall(tmp_path, {}, "--resume", given, "--dry-run", asked=[], command="run")
        assert (ran.code, json.loads(ran.stdout)) == (0, {"dry_run": True, "run": printed, "goes_on_with": ["abstract", "main-text"]}), ran.stderr
    ran = recall(tmp_path, {}, "--resume", "date-2026-06-05/20990101T000000Z", asked=[], command="run")
    assert ran.code == 1
    assert "no run named date-2026-06-05/20990101T000000Z is in" in ran.stderr


def test_a_run_named_by_its_time_alone_that_more_than_one_label_holds_is_refused_with_each_full_name(tmp_path):
    ran = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    stopped = tmp_path / json.loads(ran.stdout)["result"]
    other = stopped.parent.with_name("date-2026-06-05") / stopped.name
    shutil.copytree(stopped, other)
    ran = recall(tmp_path, {}, "--resume", stopped.name, asked=[], command="run")
    assert ran.code == 1
    assert f"recall/date-2026-06-05/{stopped.name}" in ran.stderr
    assert f"recall/{stopped.parent.name}/{stopped.name}" in ran.stderr


def test_on_a_terminal_each_step_is_summed_up_and_the_papers_of_each_tier_come_with_their_summaries(tmp_path):
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]})
    name = json.loads(ran.stdout)["run"]
    shown = ran_in(tmp_path, "recall", UNSURE, WANTED, "--resume", name, stdout=Terminal()).stdout
    flat = "".join(plain(shown).split())
    assert "Abstract" in flat
    assert "TiersInterested1Skim0Related0Out1" in flat
    assert "EntersCurate:1Interestedpaper" in flat
    assert "Out,byreasongenerality1" in flat
    assert "".join(SECOND_STEP[WANTED]["summary"].split()) in flat


def test_main_text_reads_the_version_abstract_judged_even_when_the_cache_holds_a_later_one(tmp_path):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    later = tmp_path / "home" / ".cache" / "axv" / "papers" / f"{WANTED}v2"
    shutil.copytree(later.with_name(f"{WANTED}v1"), later)
    arxiv = Arxiv()
    ran = recall(tmp_path, FIRST | {"main-text/01": [SECOND]}, asked=[UNSURE, WANTED], command="run", arxiv=arxiv)
    result = tmp_path / json.loads(ran.stdout)["result"]
    assert (ran.code, arxiv.requests) == (0, [])
    assert {row["id"]: row["version"] for row in rows_in(result / "abstract" / "papers.jsonl")} == {UNSURE: 2, WANTED: 1}
    assert {row["id"]: row["version"] for row in rows_in(result / "main-text" / "papers.jsonl")} == {UNSURE: 2, WANTED: 1}


def test_main_text_refuses_an_abstract_run_that_did_not_record_the_version_it_judged(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    ran = recall(tmp_path, plan, asked=["2026-06-05"])
    papers = tmp_path / json.loads(ran.stdout)["result"] / "abstract" / "papers.jsonl"
    papers.write_text(text({name: value for name, value in row.items() if name != "version"} for row in rows_in(papers)))
    ran = recall(tmp_path, {}, asked=["2026-06-05"], command="main-text")
    assert (ran.code, ran.calls) == (1, [])
    assert f"the Abstract step of {papers.parent.parent} does not record which version of each paper it read" in ran.stderr
    assert ran.stderr.rstrip().endswith("run it again with axv recall")


def day_judged_by_abstract(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    ran = recall(tmp_path, plan, asked=["2026-06-05"])
    assert ran.code == 0
    return tmp_path / json.loads(ran.stdout)["result"]


def test_a_paper_of_a_day_judged_again_replaces_its_judgment_in_the_current_result_of_the_day_and_keeps_the_others(tmp_path):
    first = day_judged_by_abstract(tmp_path)
    paper = DAY[0]["id"]
    again = DAY[0] | {"why": DAY[0]["why"] + "（再判）"}
    ran = recall(tmp_path, {"abstract/01": [text([again])]}, asked=["2026-06-05", paper])
    result = tmp_path / json.loads(ran.stdout)["result"]
    judged = {row["id"]: row["why"] for row in rows_in(result / "abstract" / "judgments.jsonl")}
    assert (ran.code, len(ran.calls)) == (0, 1)
    assert json.loads((result / "run.json").read_text())["abstract"]["base"] == f"recall/date-2026-06-05/{first.name}"
    assert judged == {row["id"]: row["why"] for row in DAY} | {paper: again["why"]}
    assert [row["id"] for row in rows_in(result / "abstract" / "inputs.jsonl") if row["id"] == paper] == [paper]


def test_a_paper_named_with_a_day_that_its_batch_does_not_hold_is_refused_before_any_run(tmp_path):
    ran = recall(tmp_path, {}, asked=["2026-06-05", UNCACHED, "2606.04031"])
    assert (ran.code, ran.calls) == (1, [])
    assert "the batch of 2026-06-05 does not hold every paper named: 2606.04031" in ran.stderr
    assert not (tmp_path / "recall").exists()


def test_the_inputs_of_each_step_record_the_version_and_a_checksum_of_what_each_paper_was_judged_from(tmp_path):
    ran = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]})
    result = tmp_path / json.loads(ran.stdout)["result"]
    abstracts = {row["id"]: row for row in rows_in(result / "abstract" / "inputs.jsonl")}
    texts = {row["id"]: row for row in rows_in(result / "main-text" / "inputs.jsonl")}
    read = tmp_path / json.loads(ran.stdout)["work"] / "main-text" / "chunks" / "01" / "papers" / WANTED
    assert {paper: row["version"] for paper, row in abstracts.items()} == {UNSURE: 2, WANTED: 1}
    assert all(len(row["abstract_sha256"]) == 64 for row in abstracts.values())
    body = (read / "paper.md").read_bytes() + (read / "appendix.md").read_bytes()
    assert texts[WANTED]["main_text_sha256"] == hashlib.sha256(body).hexdigest()
    assert texts[UNSURE]["question"] is None
    assert {row["from"]["abstract"]["run"] for row in texts.values()} == {f"recall/{result.parent.name}/{result.name}"}


def test_a_dry_run_lists_each_paper_and_what_would_run_without_starting_any_agent_or_making_a_run(tmp_path):
    ran = recall(tmp_path, {}, "--dry-run", asked=["2026-06-05"], command="run")
    shown = json.loads(ran.stdout)
    assert (ran.code, ran.calls, (tmp_path / "recall").exists()) == (0, [], False)
    assert shown["starts"] == "recall/date-2026-06-05/RUN"
    assert {name: plan["base"] for name, plan in shown["steps"].items()} == {"abstract": None, "main-text": None}
    assert sorted(paper["id"] for paper in shown["papers"]) == sorted(row["id"] for row in DAY)
    first = day_judged_by_abstract(tmp_path)
    ran = recall(tmp_path, {}, "--dry-run", "--step", "main-text", asked=["2026-06-05", UNSURE])
    shown = json.loads(ran.stdout)
    assert (ran.code, shown["papers"]) == (0, [{"id": UNSURE, "version": 2, "question": None}])
    assert shown["from"]["abstract"]["run"] == f"recall/date-2026-06-05/{first.name}"
    ran = recall(tmp_path, {}, "--dry-run", asked=[UNSURE, WANTED])
    shown = json.loads(ran.stdout)
    assert (ran.code, shown["starts"].startswith("recall/papers-"), "base" in shown["steps"]["abstract"]) == (0, True, False)


def test_the_papers_catalog_list_gives_for_a_day_are_the_ones_recall_judges(tmp_path):
    ran = recall(tmp_path, {}, "--dry-run", asked=["2026-06-05"])
    listed = ran_in(tmp_path, "catalog", "list", "2026-06-05")
    assert listed.code == 0
    assert sorted(json.loads(line)["id"] for line in listed.stdout.splitlines()) == sorted(paper["id"] for paper in json.loads(ran.stdout)["papers"])
