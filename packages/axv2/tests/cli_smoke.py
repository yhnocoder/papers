import gzip
import json
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def smoke(home: Path):
    cache = home / "papers"
    with ZipFile(FIXTURES / "papers.zip") as archive:
        archive.extractall(cache)

    from paper_cache import partition

    partition(cache)

    def cli(*args: str, stdin: str = "", code: int = 0):
        result = subprocess.run(
            [Path(sys.executable).with_name("axv2"), "--offline", "--config", FIXTURES / "catalog/axv.toml", *args],
            cwd=home,
            check=False,
            env={
                "HOME": str(home),
                "PATH": os.defpath,
                "AXV2_CATALOG_DIR": str(FIXTURES / "catalog"),
                "AXV2_PAPERS_DIR": str(cache),
            },
            text=True,
            input=stdin,
            capture_output=True,
        )
        assert result.returncode == code, result.stderr
        return result.stdout

    def figures(*args: str, code: int = 0):
        return cli("papers", "figures", "2612.17319v1", *args, code=code)

    figures("--render", "S3.F2", code=1)
    image = cache / "2612/2612.17319v1/figures/qwen3_trace_likelihood_length_inline.svg"
    image.parent.mkdir()
    image.write_bytes(gzip.decompress((FIXTURES / f"{image.name}.gz").read_bytes()))
    original = json.loads(figures("--fetch", "S3.F2", "-o", "original"))["figures"][0]["files"][0]
    assert home / original["path"] == home / "original" / original["src"]
    result = json.loads(figures("--render", "S3.F2", "-o", "note"))["figures"][0]
    assert result["label"] == "Figure 2" and "Qwen3-8B" in result["caption"]
    file = result["files"][0]
    assert file["src"] == f"figures/{image.name}"
    assert (home / "note" / file["src"]).read_bytes() == image.read_bytes()
    assert (home / file["path"]).read_bytes().startswith(b"\x89PNG")
    groups = json.loads(cli("papers", "figures", "2612.16026v1"))["figures"]
    assert len(next(fig for fig in groups if fig["id"] == "Ax1.F2")["images"]) == 2

    day = cli("catalog", "list", "2026-12-11")
    selected = "\n".join(line for line in day.splitlines() if json.loads(line)["id"] in {"2612.17319", "2612.17241"})
    fetched = json.loads(cli("papers", "fetch", "-", stdin=selected))["papers"]
    assert {row["name"]: row["source"] for row in fetched} == {"2612.17319v1": "html", "2612.17241v1": "pdf"}
    cli("papers", "md", "-", "-o", "out", stdin=selected)
    html = home / "out/2612.17319v1"
    assert (html / "appendix.md").stat().st_size and (html / "references.md").stat().st_size
    assert (html / "paper.md").read_text() == cli("papers", "md", "https://arxiv.org/abs/2612.17319v1")
    assert (home / "out/2612.17241v1/paper.md").read_text() == cli("papers", "md", "papers/2612/2612.17241v1/arxiv.pdf")
    batch = json.loads(cli("papers", "fetch", "-", "--source", "pdf", stdin="2612.17319\n2612.17241", code=1))["papers"]
    assert batch[0]["error"] and batch[1]["origin"] == "local"
    print("Catalog → fetch → Markdown · HTML, PDF, figures and partial failure verified")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        smoke(Path(tmp))
