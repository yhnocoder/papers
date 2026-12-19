import json
import re
import shutil
from pathlib import Path

from support.recalling import FIXTURES, REJECTED, Terminal, cached, cached_at_catalog_version, environment, recall, text
from support.served import Arxiv

from axv.cli import main

TWO_STEPS = FIXTURES / "two-steps"
FIRST_STEP = {row["id"]: row for row in map(json.loads, (TWO_STEPS / "abstract.judged.jsonl").read_text().splitlines())}
SECOND_STEP = {row["id"]: row for row in map(json.loads, (TWO_STEPS / "main-text.judged.jsonl").read_text().splitlines())}
PDF_ROW = json.loads((FIXTURES / "main-text-chunk" / "judged.jsonl").read_text().splitlines()[0])
DAY = [json.loads(line) for line in (FIXTURES / "batch-2026-06-04.judged.jsonl").read_text().splitlines()]
UNSURE, WANTED, UNCACHED = "2606.05769", "2606.06477", "2606.05489"
HTML, PDFS = "https://export.arxiv.org/html/", "https://export.arxiv.org/pdf/"
LETTING_IN = ("2606.05489v1", "2606.05769v2", "2606.06477v1", "2606.05817v1", "2606.06492v2", "2606.05342v2")
FIRST = {"abstract/01": [text([FIRST_STEP[UNSURE], FIRST_STEP[WANTED]])]}
SECOND = text([SECOND_STEP[UNSURE], SECOND_STEP[WANTED]])
BROKEN_SECOND = text([SECOND_STEP[UNSURE] | {"answer": None}, SECOND_STEP[WANTED]])


def two_steps(tmp_path, plan, *arguments, arxiv=None):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    return recall(tmp_path, plan, *arguments, asked=[UNSURE, WANTED], command="run", arxiv=arxiv)


def folders(stdout, step):
    summary = json.loads(stdout)
    return Path(summary["result"]) / step, Path(summary["work"]) / step


def read_rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def test_a_run_reads_the_main_text_of_the_papers_let_in_with_the_question_left_but_not_the_judgment(tmp_path):
    arxiv = Arxiv()
    code, stdout, _stderr, calls = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]}, arxiv=arxiv)
    summary = json.loads(stdout)
    _result, work = folders(stdout, "main-text")
    assert (code, [call["step"] for call in calls], arxiv.requests) == (0, ["abstract", "main-text"], [])
    reading = set(calls[1]["files"])
    assert {f"papers/{UNSURE}/paper.md", f"papers/{UNSURE}/appendix.md", f"papers/{WANTED}/paper.md", "papers.md", "papers.jsonl"} <= reading
    assert not [name for name in reading if "references" in name]
    given = read_rows(work / "chunks" / "01" / "papers.jsonl")
    assert [(paper["id"], paper["question"]) for paper in given] == [(UNSURE, FIRST_STEP[UNSURE]["question"]), (WANTED, None)]
    given_files = [
        path for path in work.rglob("*") if path.is_file() and ".skills" not in path.parts and path.name != "judged.jsonl" and "logs" not in path.parts
    ]
    written = "".join(path.read_text() for path in given_files if path.suffix in {".md", ".jsonl"})
    assert FIRST_STEP[UNSURE]["question"] in written
    for row in FIRST_STEP.values():
        assert row["why"] not in written
        assert row["summary"] not in written
    assert not re.search(r'"(interest|why|summary|directions)"', written)
    statistics = summary["main-text"]["statistics"]
    assert statistics["counts"]["by_tier"] == {"interested": 1, "related": 0, "out": 1}
    assert [(paper["summary"], paper["why"]) for paper in statistics["interested_papers"]] == [(SECOND_STEP[WANTED]["summary"], SECOND_STEP[WANTED]["why"])]


def test_a_paper_converted_from_a_pdf_is_read_with_the_note_that_its_appendix_and_references_are_at_its_end(tmp_path):
    cached(tmp_path, "2606.06201v1")
    code, stdout, _stderr, calls = recall(tmp_path, {"main-text/01": [text([PDF_ROW])]}, asked=["2606.06201"], command="main-text")
    _result, work = folders(stdout, "main-text")
    chunk = work / "chunks" / "01"
    assert code == 0
    assert "papers/2606.06201/appendix.md" not in calls[0]["files"]
    assert "这篇从 PDF 转出，附录和参考文献分不出来，都在这个文件的末尾" in (chunk / "papers.md").read_text()
    assert "References" in (chunk / "papers" / "2606.06201" / "paper.md").read_text()


def test_a_paper_whose_main_text_cannot_be_obtained_is_named_and_left_unjudged(tmp_path):
    cached(tmp_path, f"{WANTED}v1")
    arxiv = Arxiv().without(f"{UNCACHED}v1")
    plan = {"main-text/01": [text([SECOND_STEP[WANTED]])]}
    code, stdout, stderr, calls = recall(tmp_path, plan, asked=[UNCACHED, WANTED], command="main-text", arxiv=arxiv)
    _result, work = folders(stdout, "main-text")
    statistics = json.loads(stdout)["main-text"]["statistics"]
    assert (code, len(calls)) == (0, 1)
    assert arxiv.requests == [HTML + f"{UNCACHED}v1", PDFS + f"{UNCACHED}v1"]
    assert [paper["id"] for paper in read_rows(work / "chunks" / "01" / "papers.jsonl")] == [WANTED]
    assert [paper["id"] for paper in statistics["without_text"]] == [UNCACHED]
    assert f"No main text, so not judged: {UNCACHED}" in stderr


def test_a_refusal_while_obtaining_main_texts_stops_the_step_before_any_agent_and_asks_nothing_more(tmp_path):
    arxiv = Arxiv(**{HTML + f"{UNCACHED}v1": 429})
    code, _stdout, stderr, calls = recall(tmp_path, {}, asked=[UNCACHED, UNSURE], command="main-text", arxiv=arxiv)
    assert (code, calls, arxiv.requests) == (1, [], [HTML + f"{UNCACHED}v1"])
    assert f"axv: arXiv refused a request: export.arxiv.org answered 429 for {HTML}{UNCACHED}v1" in stderr
    assert "nothing more is requested in this run" in stderr


def test_one_agent_reads_no_more_main_text_than_a_chunk_holds(tmp_path):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    plan = {"main-text/01": [text([SECOND_STEP[UNSURE] | {"answer": None}])], "main-text/02": [text([SECOND_STEP[WANTED]])]}
    code, _stdout, _stderr, calls = recall(tmp_path, plan, "--chunk-chars", "50000", asked=[UNSURE, WANTED], command="main-text")
    assert (code, [call["chunk"] for call in calls]) == (0, ["01", "02"])


def test_an_answer_left_out_for_the_question_of_the_abstract_step_fails_the_check(tmp_path):
    code, stdout, _stderr, calls = two_steps(tmp_path, FIRST | {"main-text/01": [BROKEN_SECOND, SECOND]})
    attempts = json.loads(stdout)["main-text"]["attempts"]["01"]
    assert (code, len(calls)) == (0, 3)
    assert attempts[0]["problems"] == [f"第 1 行（{UNSURE}）answer：这篇带着摘要筛选的问题，要写出答案：{FIRST_STEP[UNSURE]['question']}"]


def test_a_run_whose_main_text_step_failed_goes_on_with_it_when_resumed_and_does_not_judge_the_abstracts_again(tmp_path):
    code, stdout, stderr, _calls = two_steps(tmp_path, FIRST | {"main-text/01": [BROKEN_SECOND, BROKEN_SECOND]})
    name = json.loads(stdout)["run"]
    assert code == 3
    assert "in its Main text step" in stderr
    assert f"--resume {name}" in stderr
    code, stdout, _stderr, calls = two_steps(tmp_path, {"main-text/01": [SECOND]}, "--resume", name)
    summary = json.loads(stdout)
    assert (code, [call["step"] for call in calls]) == (0, ["main-text"])
    assert (summary["complete"], summary["main-text"]["judged_by_attempt"]) == (True, {"01": 3})


def test_the_main_text_step_does_not_start_while_the_abstract_step_is_unfinished(tmp_path):
    code, stdout, stderr, calls = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    summary = json.loads(stdout)
    assert (code, [call["step"] for call in calls]) == (5, ["abstract"])
    assert summary["main-text"]["ended"] == "not_started"
    assert not folders(stdout, "main-text")[1].exists()
    assert "in its Abstract step" in stderr


def test_a_run_is_resumed_only_by_the_command_that_made_it(tmp_path):
    code, stdout, _stderr, _calls = two_steps(tmp_path, {"abstract/01": [REJECTED]})
    name = json.loads(stdout)["run"]
    code, _stdout, stderr, calls = recall(tmp_path, {}, "--resume", name, asked=[UNSURE, WANTED], command="abstract")
    assert (code, calls) == (1, [])
    assert f"{name} was made by axv recall run" in stderr


def test_the_expectations_of_a_run_are_compared_with_where_each_paper_ends(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} related+\n{WANTED} related+\n")
    _code, stdout, _stderr, _calls = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]}, "--expect", "cases.txt")
    compared = json.loads(stdout)["expectations"]
    [missed] = compared["not_as_expected"]
    assert (compared["as_expected"], missed["id"], missed["step"], missed["judged"]) == (1, UNSURE, "main-text", "out · generality · model")
    assert missed["note"] == SECOND_STEP[UNSURE]["answer"]


def test_a_paper_the_taste_cannot_judge_is_related_but_listed_apart_from_the_papers_judged_related(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} related\n{WANTED} related+\n")
    undecided = SECOND_STEP[UNSURE] | {"tier": "related", "reason": "unclear"}
    _code, stdout, _stderr, _calls = two_steps(tmp_path, FIRST | {"main-text/01": [text([undecided, SECOND_STEP[WANTED]])]}, "--expect", "cases.txt")
    summary = json.loads(stdout)
    statistics = summary["main-text"]["statistics"]
    assert summary["expectations"]["as_expected"] == 2
    counts = statistics["counts"]
    assert (counts["judged"], counts["by_tier"], counts["featured_candidates"]) == (2, {"interested": 1, "related": 1, "out": 0}, 1)
    assert counts["out_by_reason"] == {}
    assert ([paper["id"] for paper in statistics["cannot_judge"]], [paper["id"] for paper in statistics["interested_papers"]]) == ([UNSURE], [WANTED])


def test_expecting_a_tier_or_a_tier_and_above_tells_each_tier_apart(tmp_path):
    (tmp_path / "cases.txt").write_text(f"{UNSURE} interested+\n{WANTED} related\n")
    weak = SECOND_STEP[UNSURE] | {"tier": "related", "reason": None}
    _code, stdout, _stderr, _calls = two_steps(tmp_path, FIRST | {"main-text/01": [text([weak, SECOND_STEP[WANTED]])]}, "--expect", "cases.txt")
    compared = json.loads(stdout)["expectations"]
    assert compared["as_expected"] == 0
    missed = [(row["id"], row["expected"], row["tier"]) for row in compared["not_as_expected"]]
    assert missed == [(UNSURE, "interested+", "related"), (WANTED, "related", "interested")]
    terminal = Terminal()
    main(["recall", "run", UNSURE, WANTED, "--resume", json.loads(stdout)["run"], "--expect", "cases.txt"], environment(tmp_path, stdout=terminal))
    shown = " ".join(re.sub(r"\x1b\[[0-9;]*m", "", terminal.getvalue()).split())
    assert "expected interested+, judged related · model" in shown
    assert "expected related, judged interested · featured candidate · interesting · model" in shown


def test_main_text_of_a_day_reads_the_papers_let_in_by_the_latest_run_that_judged_every_abstract(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    code, stdout, _stderr, _calls = recall(tmp_path, plan, asked=["2026-06-04"])
    finished = json.loads(stdout)["result"]
    assert code == 0
    code, _stdout, _stderr, _calls = recall(tmp_path, {"abstract/01": [REJECTED]}, asked=["2026-06-04"])
    assert code == 5
    code, stdout, _stderr, calls = recall(tmp_path, {}, asked=["2026-06-04"], command="main-text", arxiv=Arxiv().without(*LETTING_IN))
    summary = json.loads(stdout)
    result, _work = folders(stdout, "main-text")
    assert (code, calls, summary["from"]) == (0, [], finished)
    letting_in = [row["id"] for row in DAY if row["interest"] != "no"]
    assert [paper["id"] for paper in read_rows(result / "papers.jsonl")] == letting_in
    assert [paper["id"] for paper in summary["main-text"]["statistics"]["without_text"]] == letting_in


def test_from_names_the_run_as_status_does_or_by_its_folder(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    _code, stdout, _stderr, _calls = recall(tmp_path, plan, asked=["2026-06-04"])
    finished = Path(json.loads(stdout)["result"])
    named = f"{finished.parent.name}/{finished.name}"
    for given in (named, finished.name, str(finished), str(finished.relative_to(tmp_path))):
        code, stdout, stderr, _calls = recall(tmp_path, {}, "--from", given, asked=["2026-06-04"], command="main-text", arxiv=Arxiv().without(*LETTING_IN))
        assert (code, json.loads(stdout)["from"]) == (0, str(finished)), stderr
    code, _stdout, stderr, _calls = recall(tmp_path, {}, "--from", "date-2026-06-04/20990101T000000Z", asked=["2026-06-04"], command="main-text")
    assert code == 1
    assert "no run named date-2026-06-04/20990101T000000Z is in" in stderr
    assert stderr.rstrip().endswith("no folder of that name exists either")


def test_on_a_terminal_each_step_is_summed_up_and_the_papers_of_each_tier_come_with_their_summaries(tmp_path):
    _code, stdout, _stderr, _calls = two_steps(tmp_path, FIRST | {"main-text/01": [SECOND]})
    name = json.loads(stdout)["run"]
    shown = Terminal()
    main(["recall", "run", UNSURE, WANTED, "--resume", name], environment(tmp_path, stdout=shown))
    flat = "".join(re.sub(r"\x1b\[[0-9;]*m", "", shown.getvalue()).split())
    assert "Abstract" in flat
    assert "TiersInterested1Related0Out1" in flat
    assert "EntersCurate:1Interestedpaper,1ofthemFeaturedcandidates" in flat
    assert "Interested,byreasoninteresting1" in flat
    assert "Out,byreasongenerality1" in flat
    assert "".join(SECOND_STEP[WANTED]["summary"].split()) in flat


def test_main_text_reads_the_version_abstract_judged_even_when_the_cache_holds_a_later_one(tmp_path):
    cached_at_catalog_version(tmp_path, UNSURE, WANTED)
    later = tmp_path / "home" / ".cache" / "axv" / "papers" / f"{WANTED}v2"
    shutil.copytree(later.with_name(f"{WANTED}v1"), later)
    arxiv = Arxiv()
    code, stdout, _stderr, _calls = recall(tmp_path, FIRST | {"main-text/01": [SECOND]}, asked=[UNSURE, WANTED], command="run", arxiv=arxiv)
    result = Path(json.loads(stdout)["result"])
    assert (code, arxiv.requests) == (0, [])
    assert {row["id"]: row["version"] for row in read_rows(result / "abstract" / "papers.jsonl")} == {UNSURE: 2, WANTED: 1}
    assert {row["id"]: row["version"] for row in read_rows(result / "main-text" / "papers.jsonl")} == {UNSURE: 2, WANTED: 1}


def test_main_text_refuses_an_abstract_run_that_did_not_record_the_version_it_judged(tmp_path):
    plan = {f"abstract/{number:02d}": [text(DAY[start : start + 6])] for number, start in enumerate(range(0, len(DAY), 6), 1)}
    _code, stdout, _stderr, _calls = recall(tmp_path, plan, asked=["2026-06-04"])
    papers = Path(json.loads(stdout)["result"]) / "abstract" / "papers.jsonl"
    papers.write_text(text({name: value for name, value in row.items() if name != "version"} for row in read_rows(papers)))
    code, _stdout, stderr, calls = recall(tmp_path, {}, asked=["2026-06-04"], command="main-text")
    assert (code, calls) == (1, [])
    assert f"the Abstract step of {papers.parent.parent} does not record which version of each paper it read" in stderr
    assert stderr.rstrip().endswith("run it again with axv recall run")
