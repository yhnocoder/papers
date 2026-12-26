from collections.abc import Iterable
from dataclasses import dataclass

from glossary_search import Index

from .models import Term


@dataclass(frozen=True)
class Match:
    term: Term
    matched: str


class GlossaryIndex:
    def __init__(self, terms: Iterable[Term]):
        entries = list(terms)
        self._index = Index([(t.id, [t.name, t.english, *t.aliases]) for t in entries])
        self._terms = {t.id: t for t in entries}

    def get(self, term_id: str) -> Term:
        return self._terms[term_id]

    def search(self, query: str, limit: int = 5) -> list[Match]:
        return [Match(self.get(key), matched) for key, matched in self._index.search(query, limit)]

    def detect(self, text: str) -> list[Match]:
        return [Match(self.get(key), matched) for key, matched in self._index.detect(text)]
