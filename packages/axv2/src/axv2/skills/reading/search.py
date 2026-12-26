import sys
from pathlib import Path

from axv2.glossary import GlossaryIndex, Snapshot

index = GlossaryIndex(Snapshot.model_validate_json(Path("glossary.json").read_bytes()).terms)
for query in sys.argv[1:]:
    for match in index.search(query):
        print(match.term.model_dump_json())
