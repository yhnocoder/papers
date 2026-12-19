import io
import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from support import offline
from support.served import CATALOG_CONFIG, FOLDER, HTML, PAGE, PDF, PDFS, Arxiv

from axv.cli import main

KEPT_AT = datetime(2026, 12, 14, 9, 0, tzinfo=UTC)
EXPECTED = FOLDER / "2606.06038v1"
EXPECTED_PDF = FOLDER / "2606.02755"


@dataclass(frozen=True)
class Run:
    code: int
    stdout: str
    stderr: str
    requests: list[str]
    folder: Path

    @property
    def lines(self):
        return [json.loads(line) for line in self.stdout.splitlines()]


def to_md(tmp_path, *arguments, arxiv=None, stdin=""):
    folder = tmp_path / "work"
    folder.mkdir(parents=True, exist_ok=True)
    (tmp_path / "axv.toml").write_text(CATALOG_CONFIG)
    arxiv = arxiv or Arxiv()
    stdout, stderr = io.StringIO(), io.StringIO()

    environment = offline.environment(folder, tmp_path / "home", stdin=io.StringIO(stdin), stdout=stdout, stderr=stderr, fetch=arxiv.fetch)
    code = main(["to", "md", *arguments], environment)
    for kept in (tmp_path / "home").rglob("arxiv.*"):
        os.utime(kept, (KEPT_AT.timestamp(), KEPT_AT.timestamp()))
    return Run(code, stdout.getvalue(), stderr.getvalue(), arxiv.requests, folder)


def files_in(folder):
    return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())


def test_each_paper_is_written_into_a_folder_named_by_its_version_with_what_was_done(tmp_path):
    ran = to_md(tmp_path, "2606.06038", "2606.02755", "-o", "out")
    out = ran.folder / "out"
    assert (ran.code, ran.requests) == (0, [HTML + "2606.06038v1", HTML + "2606.02755v1", PDFS + "2606.02755v1"])
    assert files_in(out) == [
        "2606.02755v1/meta.json",
        "2606.02755v1/paper.md",
        "2606.06038v1/appendix.md",
        "2606.06038v1/meta.json",
        "2606.06038v1/paper.md",
        "2606.06038v1/references.md",
    ]
    for name in ("paper.md", "appendix.md", "references.md"):
        assert (out / "2606.06038v1" / name).read_bytes() == (EXPECTED / name).read_bytes()
    assert (out / "2606.02755v1" / "paper.md").read_bytes() == (EXPECTED_PDF / "paper.md").read_bytes()
    page_line, pdf_line = ran.lines
    assert {key: page_line[key] for key in ("target", "ok", "id", "version", "source", "cached", "conversion_errors", "path")} == {
        "target": "2606.06038",
        "ok": True,
        "id": "2606.06038",
        "version": 1,
        "source": "arxiv",
        "cached": False,
        "conversion_errors": 4,
        "path": str(out / "2606.06038v1"),
    }
    assert page_line["chars"] == {"body": 14543, "appendix": 0, "references": 4259}
    assert (pdf_line["source"], pdf_line["chars"], pdf_line["conversion_errors"], pdf_line["path"]) == ("pdf", {"body": 26119}, None, str(out / "2606.02755v1"))


def test_the_record_beside_the_text_says_where_it_came_from(tmp_path):
    to_md(tmp_path, "2606.06038v1", "-o", "out")
    ran = to_md(tmp_path, "2606.06038v1", "-o", "out")
    assert json.loads((ran.folder / "out" / "2606.06038v1" / "meta.json").read_text()) == {
        "id": "2606.06038",
        "version": 1,
        "source": "arxiv",
        "cached": True,
        "downloaded_at": "2026-12-14T09:00:00+00:00",
        "tables": 4,
        "figures": 1,
        "conversion_errors": 4,
        "chars": {"body": 14543, "appendix": 0, "references": 4259},
        "axv_version": "0.1.0",
    }
    assert ran.requests == []


def test_without_a_folder_the_body_of_one_paper_goes_to_stdout_and_nothing_else_does(tmp_path):
    ran = to_md(tmp_path, "2606.06038v1")
    assert (ran.code, ran.stdout) == (0, (EXPECTED / "paper.md").read_text(encoding="utf-8"))
    assert files_in(ran.folder) == []


def test_the_parts_named_go_to_stdout_in_the_order_of_the_paper(tmp_path):
    ran = to_md(tmp_path, "2606.06038v1", "--parts", "references,body,appendix")
    body, references = (EXPECTED / "paper.md").read_text(encoding="utf-8"), (EXPECTED / "references.md").read_text(encoding="utf-8")
    assert (ran.code, ran.stdout) == (0, body + "\n" + references)


def test_without_a_folder_only_one_target_named_in_the_command_is_taken(tmp_path):
    for arguments, stdin in ((["2606.06038v1", "2606.02755"], ""), (["-"], "2606.06038v1\n")):
        ran = to_md(tmp_path, *arguments, stdin=stdin)
        assert (ran.code, ran.stdout, ran.requests) == (2, "", [])
        assert ran.stderr == "axv: without -o, exactly one target named in the command is converted, and its text goes to stdout\n"
    with_parts = to_md(tmp_path, "2606.06038v1", "-o", "out", "--parts", "body")
    assert (with_parts.code, with_parts.requests) == (2, [])
    assert with_parts.stderr == "axv: --parts chooses what goes to stdout; with -o every part is written\n"


def test_a_page_and_a_pdf_in_files_are_converted_without_a_request(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "saved.html").write_bytes(PAGE)
    (work / "Printed.PDF").write_bytes(PDF)
    ran = to_md(tmp_path, "saved.html", "Printed.PDF", "-o", "out")
    assert (ran.code, ran.requests) == (0, [])
    assert (ran.folder / "out" / "saved" / "paper.md").read_bytes() == (EXPECTED / "paper.md").read_bytes()
    assert (ran.folder / "out" / "Printed" / "paper.md").read_bytes() == (EXPECTED_PDF / "paper.md").read_bytes()
    assert [(line["target"], line["id"], line["version"], line["source"], line["cached"]) for line in ran.lines] == [
        ("saved.html", None, None, "file", None),
        ("Printed.PDF", None, None, "file", None),
    ]
    assert not (tmp_path / "home").exists()


def test_one_file_goes_to_stdout_like_one_paper(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (work / "saved.html").write_bytes(PAGE)
    ran = to_md(tmp_path, "saved.html")
    assert (ran.code, ran.stdout, ran.requests) == (0, (EXPECTED / "paper.md").read_text(encoding="utf-8"), [])


def test_a_target_that_is_neither_a_paper_nor_a_file_ends_the_run_before_any_request(tmp_path):
    ran = to_md(tmp_path, "2606.06038v1", "missing.html", "-o", "out")
    assert (ran.code, ran.stdout, ran.requests) == (2, "", [])
    assert ran.stderr == "axv: missing.html is not an arXiv identifier or an arXiv address; no file of that name exists either\n"


def test_a_page_that_cannot_be_converted_is_told_as_failed_and_the_rest_is_still_converted(tmp_path):
    broken = PAGE.replace(b'class="ltx_document', b'class="other_document')
    arxiv = Arxiv(**{HTML + "2606.06038v1": (200, broken, "")})
    ran = to_md(tmp_path, "2606.06038v1", "2606.02755", "-o", "out", arxiv=arxiv)
    assert ran.code == 3
    assert ran.lines[0] == {"target": "2606.06038v1", "ok": False, "error": "the page holds no article made by LaTeXML"}
    assert (ran.lines[1]["target"], ran.lines[1]["ok"]) == ("2606.02755", True)
    assert files_in(ran.folder / "out") == ["2606.02755v1/meta.json", "2606.02755v1/paper.md"]


def test_a_paper_that_cannot_be_obtained_fails_the_one_paper_run_with_its_reason(tmp_path):
    ran = to_md(tmp_path, "2606.09999v1", arxiv=Arxiv().without("2606.09999v1"))
    assert (ran.code, ran.stdout) == (3, "")
    assert ran.stderr.splitlines()[-1] == "axv: arXiv does not offer 2606.09999v1: it has no html of it and it has no pdf of it"


def test_converting_again_from_the_pdf_leaves_no_part_of_the_earlier_conversion_behind(tmp_path):
    to_md(tmp_path, "2606.06038v1", "-o", "out")
    served_as_pdf = Arxiv(**{PDFS + "2606.06038v1": (200, PDF, "")})
    ran = to_md(tmp_path, "2606.06038v1", "-o", "out", "--source", "pdf", arxiv=served_as_pdf)
    assert (ran.code, ran.lines[0]["source"]) == (0, "pdf")
    assert files_in(ran.folder / "out") == ["2606.06038v1/meta.json", "2606.06038v1/paper.md"]


def test_without_the_packages_for_converting_the_command_says_how_to_get_them(tmp_path, monkeypatch):
    monkeypatch.setattr("importlib.util.find_spec", lambda name: None if name == "pymupdf" else object())
    ran = to_md(tmp_path, "2606.06038v1")
    assert (ran.code, ran.stdout, ran.requests) == (1, "", [])
    assert ran.stderr == 'axv: converting papers needs more packages; install axv with its "papers" extra, written axv[papers]\n'


def test_a_paper_whose_page_breaks_off_is_converted_from_its_pdf_through_to_the_end(tmp_path):
    ran = to_md(tmp_path, "2612.17333", "-o", "out")
    assert (ran.code, ran.requests) == (0, [HTML + "2612.17333v1", PDFS + "2612.17333v1"])
    (line,) = ran.lines
    assert (line["source"], line["version"]) == ("pdf", 1)
    body = (ran.folder / "out" / "2612.17333v1" / "paper.md").read_text()
    assert ("Task formulation: a simulation of a training process" in body, "Discussion and limitations" in body, "Outlook." in body) == (True, True, True)


def test_converting_a_paper_is_told_on_a_line_of_its_own_after_obtaining_it(tmp_path):
    to_md(tmp_path, "2606.06038", "-o", "out")
    ran = to_md(tmp_path, "2606.06038", "2606.02755", "-o", "out")
    assert ran.stderr.splitlines() == [
        "Converting 2 papers",
        "Obtaining 2606.06038v1, after 0 of 2",
        "Converting the html of 2606.06038v1 into Markdown, kept in the cache, after 0 of 2",
        "Obtaining 2606.02755v1, after 1 of 2",
        "Converting the pdf of 2606.02755v1 into Markdown, just downloaded, after 1 of 2",
    ]
