FEATURED_TIER = "featured"
INTERESTED = "interested"
RELATED = "related"
NOTED = "noted"
OUT = "out"
TIERS = (FEATURED_TIER, INTERESTED, RELATED, NOTED, OUT)
MAIN_TEXT_TIERS = TIERS[1:]
LABELS = {FEATURED_TIER: "Featured", INTERESTED: "Interested", RELATED: "Related", NOTED: "Noted", OUT: "Out"}


def at_least(tier: str, floor: str) -> bool:
    return TIERS.index(tier) <= TIERS.index(floor)
