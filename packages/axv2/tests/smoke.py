import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def smoke():
    from axv2 import abstract, main_text, papers, related_papers

    paper = papers.resolve("2612.17319")
    assert paper == papers.resolve("https://arxiv.org/abs/2612.17319v1")
    source = paper.fetch()
    original = paper.html_text
    assert original is paper.text(source)
    with (
        patch.dict(os.environ, {"AXV2_OFFLINE": "0"}),
        patch("axv2.papers.fetch.arxiv", return_value=paper.path(source).read_bytes()) as download,
    ):
        paper.fetch(source, refresh=True)
        download.assert_called_once_with(paper.name, source)
    assert paper.html_text is not original and paper.html_text == original
    pdf = papers.resolve("2612.17241v1")
    assert pdf.fetch() == "pdf" and pdf.pdf_text is pdf.text("pdf")

    saved = {stage: read(FIXTURES / f"{stage}.jsonl") for stage in ("abstract", "main-text")}
    summaries = {
        row["id"]: row["summary"]
        for rows in saved.values()
        for row in rows
        if row.get("interest") == "related" or row.get("tier") == "related"
    }
    expected = {row["id"]: row for row in saved["main-text"]}

    def replay(folder, skill, model, timeout):
        stage = "abstract" if (folder / "pages").is_dir() else "main-text"
        rows = saved.pop(stage)
        papers = read(folder / "papers.jsonl")
        assert model == "sonnet"
        assert [p["id"] for p in papers] == [r["id"] for r in rows]
        if stage == "main-text":
            for paper in papers:
                assert (folder / "papers" / paper["id"] / "paper.md").read_text(encoding="utf-8").strip()
        (folder / "judged.jsonl").write_bytes((FIXTURES / f"{stage}.jsonl").read_bytes())

    with patch("axv2.judgments.run_agent", replay):
        a = abstract("2026-12-11")
        m = main_text(a)
        assert not saved and not m.missing
        assert [p.paper.name for p in m.papers] == [p.name for p in a.passed]
        assert {r.paper.id: r.judgment.model_dump() for r in m} == expected
        assert {r.paper.id: r.summary for r in related_papers(a, m)} == summaries

    with patch("axv2.judgments.run_agent", side_effect=AssertionError("Expected cached judgments")):
        cached = main_text(m.papers)
        assert cached.results == m.results
    print(f"Abstract {len(a)} → Main Text {len(m)} → cached {len(cached)}")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        papers = Path(tmp) / "papers"
        with ZipFile(FIXTURES / "papers.zip") as archive:
            archive.extractall(papers)
        with patch.dict(
            os.environ,
            {
                "HOME": tmp,
                "PREFECT_HOME": tmp,
                "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
                "PREFECT_LOGGING_LEVEL": "WARNING",
                "AXV2_CATALOG_DIR": str(FIXTURES / "catalog"),
                "AXV2_PAPERS_DIR": str(papers),
                "AXV2_OFFLINE": "1",
                "PATH": os.defpath,
            },
            clear=True,
        ):
            smoke()
