import json
import tempfile
from pathlib import Path

from .server import (
    apply_label,
    load_labels,
    papers_with_model_judgment,
    save_labels,
    validate,
)
from .static_site import merge_exported

ORDER = ["2606.00001", "2606.00002"]
IDS = set(ORDER)


def rejects(raw: dict) -> bool:
    try:
        validate(raw, IDS)
    except ValueError:
        return True
    return False


def test_reason_is_kept_only_for_no():
    assert validate({"id": "2606.00001", "interest": "want", "reason": "weak"}, IDS) == {"id": "2606.00001", "interest": "want", "reason": None, "note": ""}
    assert validate({"id": "2606.00001", "interest": "no", "reason": "narrow", "note": " 只测一个环境 "}, IDS)["note"] == "只测一个环境"


def test_invalid_labels_are_rejected():
    assert rejects({"id": "nope", "interest": "want"})
    assert rejects({"id": "2606.00001", "interest": "maybe"})
    assert rejects({"id": "2606.00001", "interest": "no"})
    assert rejects({"id": "2606.00001", "interest": "no", "reason": "boring"})


def test_labels_file_holds_one_current_line_per_paper_in_paper_order():
    with tempfile.TemporaryDirectory() as d:
        label_file = Path(d) / "labels.jsonl"
        labels = load_labels(label_file)
        apply_label(labels, {"id": "2606.00002", "interest": "want", "reason": None})
        apply_label(labels, {"id": "2606.00001", "interest": "no", "reason": "weak"})
        apply_label(labels, {"id": "2606.00002", "interest": "unsure", "reason": None})
        save_labels(label_file, labels, ORDER)
        rows = [json.loads(line) for line in label_file.read_text().splitlines()]
        assert [(row["id"], row["interest"]) for row in rows] == [("2606.00001", "no"), ("2606.00002", "unsure")]
        apply_label(labels, {"id": "2606.00001", "interest": None, "reason": None})
        save_labels(label_file, labels, ORDER)
        assert list(load_labels(label_file)) == ["2606.00002"]


def test_papers_carry_the_latest_round_and_come_in_review_order():
    with tempfile.TemporaryDirectory() as d:
        day_dir = Path(d) / "20260602"
        for number, verdicts in ((1, ("want", "want")), (2, ("no", "unsure"))):
            round_dir = day_dir / f"round_{number}"
            round_dir.mkdir(parents=True)
            rows = [{"id": paper_id, "interest": interest, "reason": {"no": "unrelated", "unsure": "conflict"}.get(interest), "direction": None, "summary_draft": "做什么", "why": "为什么"} for paper_id, interest in zip(ORDER, verdicts)]
            (round_dir / "recall.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        (day_dir / "round_3").mkdir()
        (day_dir / "papers.jsonl").write_text("".join(json.dumps({"id": paper_id, "title": "t"}) + "\n" for paper_id in ORDER))
        name, papers = papers_with_model_judgment(day_dir)
        assert name == "20260602/round_2"
        assert [(paper["id"], paper["model"]["interest"]) for paper in papers] == [("2606.00002", "unsure"), ("2606.00001", "no")]


def test_phone_export_never_overrides_a_newer_label_and_can_retract():
    made_on_computer = {"id": "2606.00001", "interest": "want", "reason": None, "note": "", "at": "2026-12-04T12:00:00+00:00"}
    older_from_phone = {"id": "2606.00001", "interest": "no", "reason": "weak", "at": "2026-12-04T11:00:00.000Z"}
    newer_from_phone = {"id": "2606.00002", "interest": "no", "reason": "narrow", "at": "2026-12-04T13:00:00.000Z"}
    retraction = {"id": "2606.00002", "interest": None, "at": "2026-12-04T14:00:00.000Z"}
    with tempfile.TemporaryDirectory() as d:
        label_file = Path(d) / "labels.jsonl"
        label_file.write_text(json.dumps(made_on_computer) + "\n")
        exported = "".join(json.dumps(row) + "\n" for row in (older_from_phone, newer_from_phone))
        assert merge_exported(exported, label_file, ORDER) == 1
        assert merge_exported(exported, label_file, ORDER) == 0
        labels = load_labels(label_file)
        assert labels["2606.00001"]["interest"] == "want" and labels["2606.00002"]["reason"] == "narrow"
        merge_exported(json.dumps(retraction) + "\n", label_file, ORDER)
        assert list(load_labels(label_file)) == ["2606.00001"]


def test_phone_export_with_unknown_paper_is_rejected_before_anything_is_written():
    exported = json.dumps({"id": "2606.00001", "interest": "want", "at": "2026-12-04T11:00:00Z"}) + "\n" + json.dumps({"id": "nope", "interest": "want", "at": "2026-12-04T11:00:01Z"}) + "\n"
    with tempfile.TemporaryDirectory() as d:
        label_file = Path(d) / "labels.jsonl"
        try:
            merge_exported(exported, label_file, ORDER)
        except ValueError:
            assert not label_file.exists()
        else:
            raise AssertionError("应当拒绝不认识的论文 id")


if __name__ == "__main__":
    for name, check in list(globals().items()):
        if name.startswith("test_"):
            check()
    print("ok")
