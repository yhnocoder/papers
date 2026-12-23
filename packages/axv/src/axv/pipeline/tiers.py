FEATURED_TIER = "featured"
INTERESTED = "interested"
SKIM = "skim"
RELATED = "related"
OUT = "out"
TIERS = (FEATURED_TIER, INTERESTED, SKIM, RELATED, OUT)
TIER_ORDER = ", ".join(TIERS)
MAIN_TEXT_TIERS = TIERS[1:]
LABELS = {FEATURED_TIER: "Featured", INTERESTED: "Interested", SKIM: "Skim", RELATED: "Related", OUT: "Out"}


def at_least(tier: str, floor: str) -> bool:
    return TIERS.index(tier) <= TIERS.index(floor)
