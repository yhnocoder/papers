import re

WHOLE = r"(?:paper|manuscript|submission|preprint|article|version|work|draft|document|entry)"
SUBJECT = rf"(?:this|the|our|my|current|previous)\s+(?:[\w-]+\s+){{0,2}}{WHOLE}\b"
PAPER = rf"(?:{SUBJECT}|it\b)"
NOW_OR_SINCE = (
    r"(?:is|are|has\s+been|have\s+been|is\s+being|are\s+being|being|needs?\s+to\s+be|should\s+be|must\s+be|will\s+be)"
)
WITHDRAWAL = re.compile(
    rf"""
    ^\W*(?:arxiv\s+admin\s+note:\s*)?(?:{WHOLE}\s+)?(?:withdraw|withdrawn|withdrawal|withdrawing|retracted)\b
    | \b(?:{SUBJECT}\s+(?:[\w-]+\s+){{0,2}}|it\s+){NOW_OR_SINCE}\s+(?:\w+\s+)?(?:withdrawn|retracted)\b
    | \b(?:needs?\s+to|has\s+to|should|must)\s+be\s+(?:withdrawn|retracted)\b
    | \b(?:withdraw|withdraws|withdrawn|withdrawing|retract|retracts|retracting)\s+{PAPER}
    | \b(?:request|requests|requested|requesting)\s+(?:for\s+)?(?:the\s+|a\s+)?(?:\w+\s+)?(?:withdrawal|retraction)\b
    | \b(?:withdrawal|retraction)\s+(?:is\s+)?requested\b
    | \b{WHOLE}\s+(?:withdrawal|retraction)\b
    | \bwithdrawn\s+by\s+(?:the\s+)?(?:authors?|arxiv)\b
    | \b(?:we|i)\s+(?:are|am)\s+withdrawing\b
    | \bauthors?\s+withdraws?\b
    """,
    re.IGNORECASE | re.VERBOSE,
)
ADMIN_NOTE = "arxiv admin note"


def withdrawn(version: int, comments: str | None) -> bool:
    if not comments:
        return False
    return (version > 1 or ADMIN_NOTE in comments.lower()) and WITHDRAWAL.search(comments) is not None
