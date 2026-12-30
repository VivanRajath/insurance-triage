"""Decision authority. Confirmed limits; plain code so nothing an agent says can move them."""
from decimal import Decimal

UNDERWRITER, SENIOR, CUO = 1, 2, 3
RANK_NAMES = {1: "Underwriter", 2: "Senior Underwriter", 3: "Chief Underwriting Officer"}
UNDERWRITER_LIMIT = Decimal(10_000_000)
SENIOR_LIMIT = Decimal(50_000_000)


def required_rank(tiv: Decimal | None, verified: bool) -> int | None:
    """None means authority cannot be determined yet."""
    if tiv is None or not verified or tiv <= 0:
        return None
    if tiv <= UNDERWRITER_LIMIT:
        return UNDERWRITER
    return SENIOR if tiv <= SENIOR_LIMIT else CUO


def decision_options(*, rank: int, user_id: int, tiv: Decimal | None, tiv_verified: bool,
                     mandatory_referral: bool, prior: list[tuple[int, str, int | None]],
                     assessed: bool, authority_reason: str = "", unread: list[str] = (),
                     appetite_checked: bool = True) -> dict:
    """What this person may do now, and why not when they may not.

    prior: earlier decisions, oldest first, as (user_id, outcome, referred_to_rank).
    """
    needed = required_rank(tiv, tiv_verified)
    final = next((p for p in prior if p[1] in ("quote", "decline")), None)
    referral = prior[-1] if prior and prior[-1][1] == "refer" else None
    blocks: dict[str, str] = {}

    def block(why: str, *outcomes: str):
        for o in outcomes:
            blocks.setdefault(o, why)

    if rank == 0:
        block("Your role has no decision authority.", "quote", "decline", "refer")
    if final:
        block("A final decision is already recorded.", "quote", "decline", "refer")
    if not assessed:
        block("A completed, up-to-date assessment is needed first.", "quote", "decline", "refer")
    if referral and rank < (referral[2] or 0):
        block(f"This submission has been referred to a {RANK_NAMES[referral[2]]}.", "quote", "decline", "refer")
    if needed is None:
        block("The TIV is not verified, so decision authority cannot be determined.", "quote", "decline")
    elif rank < needed:
        block(authority_reason or f"This TIV needs {RANK_NAMES[needed]} authority. You can refer it.", "quote", "decline")
    if not appetite_checked:
        block("The appetite check did not finish, so an exception could be hidden. Run the assessment again, or refer.", "quote", "decline")
    if unread:
        block(f"Could not be read: {', '.join(unread[:3])}. Correct the value and run a new assessment, or refer.", "quote", "decline")
    if mandatory_referral:
        if not any(p[1] == "refer" for p in prior):
            block("An appetite exception must be referred before any final decision.", "quote", "decline")
        elif not any(p[1] == "refer" and p[0] != user_id for p in prior):
            block("The person who referred an exception cannot also make the final decision.", "quote", "decline")
    if rank >= CUO:
        block("The Chief Underwriting Officer is the highest authority. "
              "An underwriter or senior underwriter records the referral.", "refer")
    return {"required_rank": needed,
            "referral_target": min(CUO, max(SENIOR, needed or 0, rank + 1)),
            "options": {o: {"allowed": o not in blocks, "reason": blocks.get(o, "")}
                        for o in ("quote", "decline", "refer")}}
