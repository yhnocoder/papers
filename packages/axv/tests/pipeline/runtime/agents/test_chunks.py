from axv.pipeline.runtime.agents.chunks import kept_skill, kept_skill_of, write_named_chunks
from axv.pipeline.runtime.runs import Run


def test_each_chunk_gets_the_skill_it_was_written_for_even_when_the_name_of_the_skill_has_a_hyphen(tmp_path):
    part = Run.at(tmp_path, "curate", "papers-0", "20261217T000000Z").part("curate")
    for skill in ("main-text", "pick"):
        kept_skill(part, skill).mkdir(parents=True)
        (kept_skill(part, skill) / "SKILL.md").write_text(skill)
    chunks = {"main-text-1": ("main-text", ["a"]), "main-text-2": ("main-text", ["b"]), "pick": ("pick", ["c"])}
    write_named_chunks(part, [], chunks, lambda _folder, _group: None)
    assert {chunk: kept_skill_of(part, chunk).name for chunk in chunks} == {"main-text-1": "main-text", "main-text-2": "main-text", "pick": "pick"}
    copied = {chunk: (part.work / "chunks" / chunk / ".skills" / "curate" / "SKILL.md").read_text() for chunk in chunks}
    assert copied == {"main-text-1": "main-text", "main-text-2": "main-text", "pick": "pick"}
