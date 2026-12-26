import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from axv2 import catalog

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def replay(root: Path, *pages: str) -> catalog.HarvestDraft:
    result = catalog.harvest(root=root, pages=[FIXTURES / "oai" / page for page in pages])
    assert isinstance(result, catalog.HarvestDraft)
    return result


def smoke(root: Path):
    catalog.import_kaggle(
        FIXTURES / "kaggle/kaggle-arxiv-metadata-2026-samples.jsonl", root=root, start_from="2026-12-14"
    )
    paper = catalog.lookup(["2601.00005"], root=root)[0]
    assert paper.version == 2
    try:
        catalog.lookup(["2601.00005v1", "2612.18768"], root=root)
    except catalog.PapersNotFound as error:
        assert error.missing == [
            catalog.MissingPaper("2601.00005", 1, [2]),
            catalog.MissingPaper("2612.18768", None, []),
        ]
    else:
        raise AssertionError("Kaggle does not contain those versions")

    draft = replay(root, "page.xml")
    try:
        catalog.publish(draft)
    except ValueError as error:
        assert "local" in str(error)
    else:
        raise AssertionError("Offline draft accepted for publication")
    catalog.save_local(draft)
    assert catalog.lookup(["2603.24549"], root=root)[0].version == 3
    assert not replay(root, "page.xml").records
    before = catalog.status(root=root)
    try:
        replay(root, "first-page-trimmed-to-3-records.xml", "bad-resumption-token.xml")
    except ValueError as error:
        assert "badResumptionToken" in str(error)
    else:
        raise AssertionError("Incomplete OAI harvest accepted")
    assert catalog.status(root=root) == before
    catalog.save_local(replay(root, "no-records-match.xml"))
    after = catalog.status(root=root)
    assert after.files == before.files and str(after.next_from) == "2026-12-19"
    print(f"Kaggle → OAI → {after.versions} versions, replay and failed pagination verified")


if __name__ == "__main__":
    with (
        TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            {"HOME": tmp, "AXV2_CONFIG": str(FIXTURES / "catalog/axv.toml"), "AXV2_OFFLINE": "1"},
            clear=True,
        ),
    ):
        smoke(Path(tmp) / "lab")
