from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Site:
    host: str
    interval: float


AR5IV_SITE = Site("ar5iv.labs.arxiv.org", 5.0)
ARXIV_SITE = Site("arxiv.org", 15.0)

OAI_PAGE_TAKES = 7.0
OAI_REST = 3.0
OAI_SITE = Site("oaipmh.arxiv.org", OAI_PAGE_TAKES + OAI_REST)
