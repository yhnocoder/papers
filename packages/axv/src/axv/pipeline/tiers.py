FEATURED_TIER = "featured"
INTERESTED = "interested"
RELATED = "related"
OUT = "out"
TIERS = (FEATURED_TIER, INTERESTED, RELATED, OUT)
TIER_ORDER = ", ".join(TIERS)
MAIN_TEXT_TIERS = TIERS[1:]
LABELS = {FEATURED_TIER: "Featured", INTERESTED: "Interested", RELATED: "Related", OUT: "Out"}


def at_least(tier: str, floor: str) -> bool:
    return TIERS.index(tier) <= TIERS.index(floor)
