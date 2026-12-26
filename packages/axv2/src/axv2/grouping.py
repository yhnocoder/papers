from collections.abc import Mapping
from hashlib import blake2b
from typing import Protocol

from pydantic import BaseModel, ConfigDict, PositiveInt


class HasId(Protocol):
    @property
    def id(self) -> str: ...


class Grouping(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True, revalidate_instances="always")
    max_papers: PositiveInt
    max_chars: PositiveInt | None = None
    seed: int = 42


def group[T: HasId](papers: list[T], grouping: Grouping, lengths: Mapping[str, int] | None = None) -> list[list[T]]:
    if not papers:
        return []
    if grouping.max_chars and lengths is None:
        raise ValueError("max_chars requires lengths")
    keys = {p.id: int.from_bytes(blake2b(f"{grouping.seed}/{p.id}".encode(), digest_size=16).digest()) for p in papers}

    if len(keys) != len(papers):
        raise ValueError("Each paper ID must occur only once")

    def split(batch: list[T]) -> list[list[T]]:
        fits = len(batch) <= grouping.max_papers
        if fits and grouping.max_chars is not None and lengths is not None:
            fits = sum(lengths[p.id] for p in batch) <= grouping.max_chars
        if fits or len(batch) == 1:
            return [batch]
        differing = keys[batch[0].id] ^ keys[batch[-1].id]
        if not differing:
            return [[p] for p in batch]
        bit = 1 << (differing.bit_length() - 1)
        cut = next(i for i, p in enumerate(batch) if keys[p.id] & bit)
        return split(batch[:cut]) + split(batch[cut:])

    return split(sorted(papers, key=lambda p: (keys[p.id], p.id)))
