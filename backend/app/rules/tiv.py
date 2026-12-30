"""TIV reconciliation. Arithmetic and comparison only: it reports conflicts, never settles them."""
import hashlib
import json
import re
from dataclasses import dataclass, field
from decimal import Decimal

from .authority import required_rank

METHODOLOGY = (
    "TIV = sum over every scheduled location of building value + contents value + business income value, "
    "using the amounts written in the property schedule. The result is compared with the schedule's own "
    "stated total and with the total stated in the application. Duplicate rows are flagged and still "
    "counted until a person removes them; missing values are flagged and counted as zero, so the figure "
    "is incomplete until a person completes it. Any difference above the configured tolerance, or any value whose "
    "source could not be confirmed, requires human verification.")
PARTS = ("building_value", "contents_value", "business_income_value")
PART_NAMES = {"building_value": "building", "contents_value": "contents", "business_income_value": "business income"}


@dataclass
class Loc:
    doc: str
    no: str
    address: str = ""
    values: dict = field(default_factory=dict)  # part -> Decimal | None
    stated_total: Decimal | None = None
    refs: dict = field(default_factory=dict)  # column -> ref
    unverified: list = field(default_factory=list)  # columns whose evidence check failed
    unread: dict = field(default_factory=dict)  # column -> text that is there but is not an amount


@dataclass
class Stated:
    amount: Decimal
    ref: str
    doc: str
    verified: bool


ABBREV = {"street": "st", "avenue": "ave", "road": "rd", "drive": "dr", "boulevard": "blvd", "lane": "ln",
          "highway": "hwy", "parkway": "pkwy", "court": "ct", "suite": "ste", "north": "n", "south": "s",
          "east": "e", "west": "w"}


def address_key(address: str) -> str:
    words = re.sub(r"[^a-z0-9 ]", " ", address.lower()).split()
    return " ".join(ABBREV.get(w, w) for w in words)


def _same_place(a: str, b: str) -> bool:
    """Exact after normalising, or one address is the other plus city/state/ZIP."""
    ka, kb = address_key(a), address_key(b)
    return bool(ka and kb) and (ka == kb or (min(len(ka), len(kb)) > 8 and
                                             (kb.startswith(ka + " ") or ka.startswith(kb + " "))))


def usd(n: Decimal | None) -> str:
    return "not stated" if n is None else f"${n:,.0f}" if n == n.to_integral() else f"${n:,.2f}"


def reconcile(schedule: list[Loc], application_locs: list[Loc], application: list[Stated],
              schedule_stated: list[Stated], tolerance: Decimal = Decimal(1),
              other_stated: list[Stated] = (), unread_totals: list[tuple[str, str]] = ()) -> dict:
    issues: list[dict] = []

    def issue(kind, title, detail, refs, impact=None):
        issues.append({"kind": kind, "title": title, "detail": detail,
                       "refs": [r for r in dict.fromkeys(refs) if r], "impact": str(impact) if impact is not None else None})

    breakdown, total = [], Decimal(0)
    for loc in schedule:
        present = {p: loc.values.get(p) for p in PARTS}
        subtotal = sum((v for v in present.values() if v is not None), Decimal(0))
        missing = [p for p, v in present.items() if v is None]
        breakdown.append({"doc": loc.doc, "location_no": loc.no, "address": loc.address,
                          **{p: None if v is None else str(v) for p, v in present.items()},
                          "calculated": str(subtotal),
                          "stated_total": None if loc.stated_total is None else str(loc.stated_total),
                          "refs": loc.refs, "missing": missing, "unread": loc.unread})
        total += subtotal
        for p, text in loc.unread.items():
            issue("unread_value", f"Location {loc.no}: value could not be read",
                  f'The {PART_NAMES.get(p, "total")} value says "{text}". It counts as zero until a person corrects it.', [loc.refs.get(p)])
        blank = [p for p in missing if p not in loc.unread]
        if blank:
            issue("missing_valuation", f"Location {loc.no}: value missing",
                  f"No {' or '.join(PART_NAMES[p] for p in blank)} value is given for {loc.address or loc.no}.",
                  list(loc.refs.values())[:3])
        if loc.stated_total is not None and not missing and abs(loc.stated_total - subtotal) > tolerance:
            issue("location_total", f"Location {loc.no}: row does not add up",
                  f"The values add to {usd(subtotal)} but the row states {usd(loc.stated_total)}.",
                  [loc.refs.get("stated_total"), *(loc.refs.get(p) for p in PARTS)], loc.stated_total - subtotal)
        bad = [c for c in loc.unverified if c in PARTS]
        if bad:
            issue("unverified_value", f"Location {loc.no}: value could not be confirmed",
                  f"The {', '.join(PART_NAMES[c] for c in bad)} value was not found at its cited source.",
                  [loc.refs.get(c) for c in bad])

    for i, a in enumerate(schedule):
        for b in schedule[i + 1:]:
            if a.doc == b.doc and _same_place(a.address, b.address):
                issue("duplicate_location", f"Locations {a.no} and {b.no} look like the same property",
                      f'"{a.address}" and "{b.address}" are both scheduled. Both are counted for now.',
                      [a.refs.get("address"), b.refs.get("address")])
    docs = sorted({loc.doc for loc in schedule})
    if len(docs) > 1:
        issue("multiple_schedules", "More than one property schedule was supplied",
              f"Documents {', '.join(docs)} each list locations. Confirm which one applies.",
              [next(iter(loc.refs.values()), None) for d in docs for loc in schedule if loc.doc == d][:4])
    if not schedule:
        issue("no_schedule", "No property schedule values were found",
              "TIV cannot be calculated without a schedule of values.", [])

    if schedule and application_locs:
        for loc in application_locs:
            if loc.address and not any(_same_place(loc.address, s.address) for s in schedule):
                issue("missing_location", "Application location is not on the schedule",
                      f'"{loc.address}" appears in the application but not in the schedule.', [loc.refs.get("address")])
        for loc in schedule:
            if loc.address and not any(_same_place(loc.address, a.address) for a in application_locs):
                issue("missing_location", f"Scheduled location {loc.no} is not in the application",
                      f'"{loc.address}" appears in the schedule but not in the application.', [loc.refs.get("address")])

    for name, stated in (("application", application), ("schedule", schedule_stated)):
        if len({s.amount for s in stated}) > 1:
            issue("conflicting_value", f"The {name} states more than one TIV",
                  "Stated totals: " + ", ".join(usd(s.amount) for s in stated) + ".", [s.ref for s in stated])
        for s in stated:
            if not s.verified:
                issue("unverified_value", f"The {name} TIV could not be confirmed",
                      f"{usd(s.amount)} was not found at its cited source.", [s.ref])
    app_tiv = application[0].amount if application else None
    sched_tiv = schedule_stated[0].amount if schedule_stated else None
    calculated = total if schedule else None
    for ref, text in unread_totals:
        issue("unread_value", "A stated TIV could not be read", f'It says "{text}".', [ref])
    if app_tiv is None and not unread_totals:
        issue("missing_total", "The application does not state a TIV",
              "There is nothing to compare the schedule against.", [])
    value_refs = [r for loc in schedule for p in PARTS if (r := loc.refs.get(p))]
    if schedule and sched_tiv is not None and abs(sched_tiv - total) > tolerance:
        issue("conflicting_value", "The schedule's total does not match the rows that were read",
              f"The schedule states {usd(sched_tiv)}; the rows read add to {usd(total)}, "
              f"a difference of {usd(abs(sched_tiv - total))}. A row may have been missed or misread, or the document may be wrong.",
              [s.ref for s in schedule_stated] + value_refs[:6], sched_tiv - total)
    if schedule and app_tiv is not None and abs(app_tiv - total) > tolerance:
        issue("conflicting_value", "Application TIV does not match the property schedule",
              f"The application states {usd(app_tiv)}; the schedule adds to {usd(total)}, "
              f"a difference of {usd(abs(app_tiv - total))}.",
              [s.ref for s in application] + [s.ref for s in schedule_stated] + value_refs[:6], app_tiv - total)

    for s in other_stated:
        if schedule and abs(s.amount - total) > tolerance:
            issue("conflicting_value", f"Another document ({s.doc}) states a different TIV",
                  f"It states {usd(s.amount)}; the schedule adds to {usd(total)}.", [s.ref], s.amount - total)

    candidates = {v for v in (app_tiv, sched_tiv, calculated) if v}
    ranks = {required_rank(v, True) for v in candidates}
    fingerprint = hashlib.sha256(json.dumps(
        [[(b["address"], b["calculated"], b["missing"]) for b in breakdown], str(app_tiv), str(sched_tiv),
         sorted(i["kind"] for i in issues)], sort_keys=True).encode()).hexdigest()
    return {"status": "verification_required" if issues else "reconciled",
            "application_tiv": app_tiv, "schedule_stated_tiv": sched_tiv, "schedule_calculated_tiv": calculated,
            "breakdown": breakdown, "discrepancies": issues, "crosses_authority": len(ranks) > 1,
            "methodology": METHODOLOGY, "fingerprint": fingerprint}
