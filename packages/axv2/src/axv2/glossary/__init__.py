from typing import TYPE_CHECKING

from .models import Definition, Mention, Note, PaperTerm, ReadingTerms, Reference, Snapshot, Term
from .review import GlossaryResult, Review, prepare
from .search import GlossaryIndex, Match
from .store import (
    add,
    archive,
    delete,
    detect,
    get,
    merge,
    papers,
    references,
    relate,
    related,
    replace_references,
    search,
    set_context,
    set_locked,
    snapshot,
    update,
)

if TYPE_CHECKING:
    from .flow import collect

__all__ = [
    "Definition",
    "GlossaryIndex",
    "GlossaryResult",
    "Match",
    "Mention",
    "Note",
    "PaperTerm",
    "ReadingTerms",
    "Reference",
    "Review",
    "Snapshot",
    "Term",
    "add",
    "archive",
    "collect",
    "delete",
    "detect",
    "get",
    "merge",
    "papers",
    "prepare",
    "references",
    "relate",
    "related",
    "replace_references",
    "search",
    "set_context",
    "set_locked",
    "snapshot",
    "update",
]


def __getattr__(name: str):
    if name == "collect":
        from .flow import collect

        return collect
    raise AttributeError(name)
