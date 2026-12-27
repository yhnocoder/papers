import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from axv2 import Paper, glossary
from axv2.glossary import GlossaryIndex, ReadingTerms, Reference, Term


def manage(cp: Term, tp: Term):
    before = glossary.snapshot()
    glossary.add(cp)
    glossary.add(tp)
    glossary.relate(cp.id, tp.id)
    assert glossary.related(tp.id)[0].id == cp.id
    tree = Paper(id="2612.16864", version=1)
    alias = cp.model_copy(update={"id": "cp"})
    glossary.add(alias)
    glossary.replace_references(tree, {alias.id: "根据各块实际扫描的历史量分配计算任务。", cp.id: None})
    saved = glossary.Note(
        paper=tree,
        title="Tree-MSA",
        body="在[[cp|上下文并行]]下",
        terms={"cp": glossary.Mention(context=glossary.references(tree)[alias.id])},
    )
    glossary.merge(alias.id, cp.id)
    assert glossary.get(alias.id).id == cp.id
    assert glossary.references(tree) == {cp.id: "根据各块实际扫描的历史量分配计算任务。"}
    assert glossary.papers(cp.id)[0].paper == tree
    result = glossary.Review().resolve([saved], glossary.snapshot())
    assert result.bodies[tree.name] == "在[[context-parallelism|上下文并行]]下"
    assert result.paper_terms == tuple(glossary.papers(cp.id))
    try:
        glossary.replace_references(tree, {alias.id: None})
    except KeyError:
        assert glossary.papers(cp.id)[0].paper == tree
    else:
        raise AssertionError("A merged ID cannot replace current references")
    try:
        glossary.delete(cp.id)
    except ValueError:
        assert glossary.related(tp.id)[0].id == cp.id
    else:
        raise AssertionError("Deleting a referenced term would break existing notes")
    glossary.archive(cp.id)
    archived = glossary.Review().resolve([saved], glossary.snapshot())
    assert archived.bodies[tree.name] == "在上下文并行下" and not archived.paper_terms
    assert not glossary.related(tp.id)
    assert glossary.get(cp.id).definition == cp.definition
    glossary.delete(tp.id)
    assert glossary.snapshot().terms == before.terms


def smoke():
    rows = json.loads((Path(__file__).parent / "fixtures/glossary.json").read_text())
    index = GlossaryIndex(Term.model_validate(row) for row in rows)
    for query in ["CP", "上下文并行训练", "Context_Parallelism", "context paralellism"]:
        assert index.search(query)[0].term.id == "context-parallelism"
    assert [m.term.id for m in index.search("OPD")] == ["opd"]
    assert not index.detect("CPU")
    assert [m.term.id for m in index.search("OPSD")] == ["opsd"]
    assert [m.term.id for m in index.detect("多卡上下文并行（CP）")] == ["context-parallelism"]
    known = {row["id"]: Term.model_validate(row) for row in rows}
    note = ReadingTerms.model_validate(
        {
            "terms": {
                "context-parallelism": {"context": "根据各块实际扫描的历史量分配计算任务。"},
                "tensor-parallelism": {},
            }
        }
    )
    body = "在[[context-parallelism|上下文并行]]下"
    assert note.resolve(body, {}, known) == (
        body,
        {"context-parallelism": "根据各块实际扫描的历史量分配计算任务。", "tensor-parallelism": None},
    )
    _, refs = note.resolve(body, {"context-parallelism": Reference(id="context-parallelism", context=None)}, known)
    assert refs["context-parallelism"] is None
    paper = Paper(id="2612.16864", version=1)
    reading = glossary.Note(paper=paper, title="Tree-MSA", body=body, terms=note.terms)
    snapshot = glossary.Snapshot(terms=tuple(known.values()))
    request = glossary.prepare([reading], snapshot)
    assert (
        json.loads(request["contexts.json"])["context-parallelism"]["papers"][paper.name]
        == note.terms["context-parallelism"].context
    )
    result = glossary.Review().resolve([reading], snapshot)
    assert result.bodies[paper.name] == body
    assert {r.term_id for r in result.paper_terms} == set(note.terms)
    manage(known["context-parallelism"], known["tensor-parallelism"])
    print("Search, detection, note references, merge, rollback and archive verified")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, patch.dict(os.environ, {"HOME": tmp, "AXV2_OFFLINE": "1"}, clear=True):
        smoke()
