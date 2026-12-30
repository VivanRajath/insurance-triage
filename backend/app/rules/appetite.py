"""Evaluates one published guide version against normalised facts."""
from dataclasses import dataclass, field

DEFAULT_SETTINGS = {
    "min_confidence": 0.7,
    "tiv_tolerance": 1,
    "colours": {"outside": "RED", "refer": "RED", "tiv_conflict_crossing_authority": "RED",
                "tiv_conflict": "YELLOW", "missing": "YELLOW", "inconsistent": "YELLOW",
                "eligible": "GREEN", "judgement": "GREY", "unverified": "GREY"},
}
COLOURS = {"RED", "YELLOW", "GREEN", "GREY"}
EXCEPTION_OUTCOMES = ("outside", "refer")


def check_settings(s: dict) -> str | None:
    """Admins may tune colours, but not in a way that hides an exception or an unknown."""
    c = s.get("colours", {})
    if set(c) != set(DEFAULT_SETTINGS["colours"]) or not set(c.values()) <= COLOURS:
        return "Every classification needs one of RED, YELLOW, GREEN or GREY"
    if c["outside"] != "RED" or c["refer"] != "RED":
        return "Appetite exceptions and referral triggers must stay RED"
    if any(v == "GREEN" for k, v in c.items() if k != "eligible"):
        return "Only verified, eligible criteria can be GREEN"
    if not 0.5 <= float(s.get("min_confidence", 0)) <= 1:
        return "Minimum confidence must be between 0.5 and 1"
    if not 0 <= float(s.get("tiv_tolerance", -1)) <= 1000:
        return "TIV tolerance must be between $0 and $1,000"
    return None


@dataclass
class Fact:
    value: object = None
    refs: list = field(default_factory=list)
    confidence: float = 0.0
    verified: bool = False
    state: str = "known"  # known | missing | unread | unclear | unassessed
    note: str = ""
    unread: str = ""  # a known fact, but part of what it rests on could not be read


OPS = {
    "in": lambda v, x: v in x,
    "not_in": lambda v, x: v not in x,
    "eq": lambda v, x: v == x,
    "gt": lambda v, x: float(v) > float(x),
    "gte": lambda v, x: float(v) >= float(x),
    "lt": lambda v, x: float(v) < float(x),
    "lte": lambda v, x: float(v) <= float(x),
    "between": lambda v, x: float(x[0]) <= float(v) <= float(x[1]),
}


def evaluate(rules: list, facts: dict, settings: dict) -> list[dict]:
    """facts: {(scope, subject): {fact_name: Fact}}. Returns one finding per criterion and subject."""
    colours, out = settings["colours"], []
    groups: dict[str, list] = {}
    for r in rules:
        if r.active:
            groups.setdefault(r.criterion, []).append(r)
    for criterion, group in groups.items():
        lead = group[0]
        for (scope, subject), known in facts.items():
            if scope != lead.scope:
                continue
            fact = known.get(lead.fact, Fact(state="missing"))
            name = f"{criterion} – {subject}" if subject else criterion

            def add(rule, colour_key, explanation, exception=False, action="", unread=False):
                out.append({"category": lead.category, "criterion": name, "colour": colours[colour_key],
                            "is_exception": exception, "unread": unread, "explanation": explanation,
                            "rule_code": rule.code if rule else "", "rule_page": rule.page if rule else None,
                            "rule_text": rule.text if rule else "", "evidence": fact.refs,
                            "recommended_action": action or (rule.action if rule else "")})

            if fact.state == "unassessed":
                add(None, "unverified", f"Not assessed: {fact.note}", action="Re-run the assessment or review by hand.")
                continue
            if fact.state == "unread" or fact.unread:
                add(lead, "missing", fact.unread or fact.note, action="Correct the value from the document, then run a new assessment.", unread=True)
            if fact.state == "unread":
                continue
            if fact.state == "missing":
                add(lead, "missing", fact.note or "The documents do not give this information.",
                    action="Ask the broker for this information.")
                continue
            if fact.state == "unclear":
                add(None, "judgement", fact.note or "The documents do not support a clear answer.",
                    action="An underwriter should judge this criterion.")
                continue
            hits = [r for r in group if OPS[r.op](fact.value, r.value)]
            bad = [r for r in hits if r.outcome in EXCEPTION_OUTCOMES]
            info = [r for r in hits if r.outcome == "info"]
            note = f" {fact.note}" if fact.note else ""
            for r in bad:  # an exception stands even when evidence is weak
                weak = "" if fact.verified else " The source of this fact still needs to be confirmed."
                add(r, r.outcome, f"{r.title}.{note}{weak}", True)
            for r in info:
                add(r, "missing", f"{r.title}.{note}")
            if bad or info or fact.unread:
                continue
            good = next((r for r in hits if r.outcome == "eligible"), None)
            if not good:
                add(None, "judgement", f'No guide rule covers "{fact.value}".{note}',
                    action="An underwriter should judge this criterion.")
            elif not fact.verified or fact.confidence < settings["min_confidence"]:
                add(good, "unverified", f"Appears eligible, but the supporting evidence is not strong enough to confirm.{note}",
                    action="Check the source document.")
            else:
                add(good, "eligible", f"{good.title}.{note}")
    return out
