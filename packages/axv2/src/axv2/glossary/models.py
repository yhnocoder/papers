import re
from collections.abc import Mapping
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from ..papers import Paper

TermId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
MARK = re.compile(r"\[\[([^\]|\n]+)(?:\|([^\]\n]+))?\]\]")


class Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Definition(Model):
    name: Text
    english: Text
    definition: Text
    aliases: tuple[Text, ...] = ()


class Term(Definition):
    id: TermId
    related_to: tuple[TermId, ...] = ()


class Mention(Model):
    context: Text | None = None
    candidate: Definition | None = None


class Reference(Model):
    id: TermId
    context: Text | None


class ReadingTerms(Model):
    terms: dict[TermId, Mention] = Field(default_factory=dict)

    def mentions(self, body: str) -> dict[str, Mention]:
        return {m[1]: Mention() for m in MARK.finditer(body)} | self.terms

    def resolve(
        self, body: str, decisions: dict[str, Reference | None], known: Mapping[str, Term]
    ) -> tuple[str, dict[str, str | None]]:
        mentions = self.mentions(body)
        if extra := decisions.keys() - mentions.keys():
            raise ValueError(f"Unknown mentions: {sorted(extra)}")
        refs: dict[str, str | None] = {}
        mapping: dict[str, str | None] = {}
        for key, mention in mentions.items():
            if key in decisions:
                ref = decisions[key]
                if ref is None:
                    mapping[key] = None
                    continue
            elif mention.candidate is not None:
                raise ValueError(f"Unresolved candidate: {key}")
            else:
                ref = Reference(id=key, context=mention.context)
            if ref.id not in known:
                raise ValueError(f"Unknown term: {ref.id}")
            mapping[key] = ref.id
            if ref.context and refs.get(ref.id) not in (None, ref.context):
                raise ValueError(f"Conflicting contexts for {ref.id} in one note")
            refs[ref.id] = ref.context or refs.get(ref.id)

        def replace(match: re.Match[str]) -> str:
            key, label = match.groups()
            final = mapping[key]
            if final is None:
                candidate = mentions[key].candidate or known.get(key)
                if not candidate:
                    raise ValueError(f"Unknown term: {key}")
                return label or candidate.name
            return f"[[{final}|{label}]]" if label else f"[[{final}]]"

        return MARK.sub(replace, body), refs


class Note(ReadingTerms):
    paper: Paper
    title: Text
    body: str
    summary: Text | None = None


class PaperTerm(Model):
    revision: str | None = None
    paper: Paper
    term_id: TermId
    context: Text | None = None


class Retired(Model):
    name: Text
    redirect_to: TermId | None


class Snapshot(Model):
    terms: tuple[Term, ...] = ()
    reserved: dict[TermId, Retired] = Field(default_factory=dict)
    locked: tuple[TermId, ...] = ()

    @model_validator(mode="after")
    def check_ids(self) -> Self:
        ids = {term.id for term in self.terms}
        if any(t.redirect_to and t.redirect_to not in ids for t in self.reserved.values()):
            raise ValueError("Unknown redirect in glossary")
        if not set(self.locked) <= ids:
            raise ValueError("Unknown locked term")
        if len(ids) != len(self.terms) or ids.intersection(self.reserved):
            raise ValueError("Duplicate or reserved term ID in glossary")
        return self
