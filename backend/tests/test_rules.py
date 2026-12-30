from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.agents.definitions import AGENTS
from app.agents.gateway import BadOutput, parse_strict
from app.agents.schemas import TivOutput
from app.documents.evidence import check, to_money
from app.rules.appetite import DEFAULT_SETTINGS, Fact, check_settings, evaluate
from app.rules.authority import decision_options, required_rank
from app.rules.guide_data import PAGES, RULES
from app.rules.tiv import Loc, Stated, reconcile

M = 1_000_000


@pytest.mark.parametrize("tiv,rank", [("0.01", 1), ("10000000", 1), ("10000000.01", 2), ("50000000", 2), ("50000000.01", 3), ("900000000", 3)])
def test_authority_limits_are_inclusive(tiv, rank):
    assert required_rank(Decimal(tiv), True) == rank


def test_unverified_or_missing_tiv_gives_no_authority():
    assert required_rank(Decimal(5 * M), False) is None
    assert required_rank(None, True) is None
    assert required_rank(Decimal(0), True) is None


def options(rank=1, tiv=5 * M, verified=True, exception=False, prior=(), assessed=True, user=1):
    return decision_options(rank=rank, user_id=user, tiv=Decimal(tiv), tiv_verified=verified, mandatory_referral=exception,
                            prior=list(prior), assessed=assessed)


def allowed(**kw):
    return {k for k, v in options(**kw)["options"].items() if v["allowed"]}


def test_decision_options():
    assert allowed() == {"quote", "decline", "refer"}
    assert allowed(rank=0) == set()
    assert allowed(tiv=20 * M) == {"refer"}
    assert allowed(verified=False) == {"refer"}
    assert allowed(assessed=False) == set()
    assert allowed(prior=[(1, "quote", None)]) == set()


@pytest.mark.parametrize("tiv", [1, 5 * M, 20 * M, 90 * M])
@pytest.mark.parametrize("rank", [1, 2, 3])
def test_exception_can_never_be_decided_without_referral(tiv, rank):
    assert not allowed(rank=rank, tiv=tiv, exception=True) & {"quote", "decline"}


def test_exception_after_referral():
    prior = [(1, "refer", 2)]
    assert allowed(rank=1, exception=True, prior=prior) == set()
    assert "quote" in allowed(rank=2, user=2, exception=True, prior=prior)
    assert not allowed(rank=2, user=1, exception=True, prior=prior) & {"quote", "decline"}  # not your own referral
    assert options(rank=1, tiv=90 * M, exception=True)["referral_target"] == 3


# ---------- TIV ----------
def loc(no, addr, b, c, i, total=None, doc="D2"):
    vals = [None if v is None else Decimal(v) for v in (b, c, i)]
    return Loc(doc, str(no), addr, dict(zip(("building_value", "contents_value", "business_income_value"), vals)),
               None if total is None else Decimal(total), {"address": f"{doc}:S!B{no}", "building_value": f"{doc}:S!I{no}"})


def st(n, doc="D1", ok=True):
    return [Stated(Decimal(n), f"{doc}:p1:l1", doc, ok)]


def kinds(r):
    return {i["kind"] for i in r["discrepancies"]}


def test_tiv_reconciles():
    r = reconcile([loc(1, "1 High Street", 5, 3, 2, 10), loc(2, "2 Low Road", 5, 0, 0)], [], st(15), st(15, "D2"))
    assert r["status"] == "reconciled" and r["schedule_calculated_tiv"] == 15


def test_tiv_conflict_is_reported_not_resolved():
    r = reconcile([loc(1, "1 High Street", 11 * M, 0, 0)], [], st(9 * M), st(11 * M, "D2"))
    assert r["status"] == "verification_required" and r["crosses_authority"]
    assert (r["application_tiv"], r["schedule_calculated_tiv"]) == (9 * M, 11 * M)


@pytest.mark.parametrize("schedule,app,stated,kind", [
    ([loc(1, "715 Rail Yard Road", 5, 0, 0), loc(2, "715 Rail Yard Rd", 5, 0, 0)], [], 10, "duplicate_location"),
    ([loc(1, "1 High Street", 5, None, 0)], [], 5, "missing_valuation"),
    ([loc(1, "1 High Street", 500, 0, 0, 900)], [], 500, "location_total"),
    ([loc(1, "1 High Street", 5, 0, 0)], [Loc("D1", "9", "9 Other Place, Dayton")], 5, "missing_location"),
    ([], [], 5, "no_schedule")])
def test_tiv_problems(schedule, app, stated, kind):
    r = reconcile(schedule, app, st(stated), [])
    assert kind in kinds(r) and r["status"] == "verification_required"


def test_unconfirmed_or_other_totals_need_a_person():
    good = [loc(1, "1 High Street", 5, 0, 0)]
    assert "unverified_value" in kinds(reconcile(good, [], st(5, ok=False), []))
    assert "conflicting_value" in kinds(reconcile(good, [], st(5), [], other_stated=st(900, "D3")))
    assert "missing_total" in kinds(reconcile(good, [], [], []))


# ---------- appetite ----------
RULE_ROWS = [SimpleNamespace(**r, active=True) for r in RULES]


def judge(scope, name, value, **kw):
    kw = {"verified": True, "confidence": 0.9, **kw}
    out = evaluate(RULE_ROWS, {(scope, "X"): {name: Fact(value, ["r"], **kw)}}, DEFAULT_SETTINGS)
    lead = {r["criterion"] for r in RULES if r["fact"] == name}
    return [(f["colour"], f["is_exception"], f["rule_code"]) for f in out if f["criterion"].split(" – ")[0] in lead]


@pytest.mark.parametrize("scope,fact,value,colour,exception", [
    ("operation", "industry", "offices", "GREEN", False), ("operation", "industry", "chemical_processing", "RED", True),
    ("operation", "industry", "other", "RED", True), ("location", "construction", "masonry", "GREEN", False),
    ("location", "construction", "frame", "RED", True), ("location", "state", "OH", "GREEN", False),
    ("location", "state", "FL", "RED", True), ("location", "state", "AK", "RED", True),
    ("location", "year_built", 1980, "GREEN", False), ("location", "year_built", 1979, "RED", True),
    ("location", "sprinklered", "partial", "RED", True), ("location", "location_tiv", 40 * M, "GREEN", False),
    ("submission", "gl_occurrence_limit", 1 * M, "GREEN", False), ("submission", "gl_occurrence_limit", 1 * M + 1, "RED", True),
    ("submission", "claims_count", 3, "GREEN", False), ("submission", "claims_count", 4, "RED", True),
    ("submission", "has_loss_history", False, "YELLOW", False), ("submission", "has_loss_history", True, "GREEN", False)])
def test_rule_outcomes(scope, fact, value, colour, exception):
    assert [r[:2] for r in judge(scope, fact, value)] == [(colour, exception)]


@pytest.mark.parametrize("kw,colour", [({"verified": False}, "GREY"), ({"confidence": 0.5}, "GREY"), ({"state": "missing"}, "YELLOW"),
                                       ({"state": "unclear"}, "GREY"), ({"state": "unassessed"}, "GREY")])
def test_doubt_is_never_green(kw, colour):
    assert judge("location", "construction", "masonry", **kw)[0][0] == colour


def test_weak_evidence_does_not_hide_an_exception():
    assert judge("location", "construction", "frame", verified=False)[0][:2] == ("RED", True)


def test_settings_cannot_hide_exceptions():
    assert check_settings(DEFAULT_SETTINGS) is None
    for key, colour in (("refer", "YELLOW"), ("missing", "GREEN"), ("unverified", "GREEN")):
        assert check_settings({**DEFAULT_SETTINGS, "colours": {**DEFAULT_SETTINGS["colours"], key: colour}})


def test_guide_has_22_pages_and_unique_codes():
    assert sorted(PAGES) == list(range(1, 23))
    assert len({r["code"] for r in RULES}) == len(RULES)


# ---------- evidence ----------
INDEX = {"D1:p1:l1": "Total insured value (TIV): $9,600,000", "D1:p1:l2": "Operations: sells packaged paper goods for", "D1:p1:l3": "retail customers",
         "D2:S!I5": "5100000", "D2:S!D5": "IN"}


@pytest.mark.parametrize("value,ref,status", [
    ("$9,600,000", "D1:p1:l1", "matched"), ("9600000", "D1:p1:l1", "matched"), ("$9,700,000", "D1:p1:l1", "unmatched"),
    ("600,000", "D1:p1:l1", "unmatched"), ("$5,100,000", "D2:S!I5", "matched"), ("IN", "D2:S!D5", "matched"), ("I", "D2:S!D5", "unmatched"),
    ("sells packaged paper goods for retail customers", "D1:p1:l2", "matched"), ("$1", "D9:p1:l1", "source_not_found"),
    ("NOT_FOUND", "D1:p1:l1", "missing"), ("", "", "missing")])
def test_evidence(value, ref, status):
    assert check(value, ref, INDEX) == status


def test_money():
    assert to_money("$1.5 million") == 1_500_000 and to_money("about 5 to 6") is None and to_money("$12,000,000.50") == Decimal("12000000.50")


# ---------- structured output ----------
def test_truncated_reply_is_rejected_not_repaired():
    with pytest.raises(BadOutput):
        parse_strict('{"explanation": "ok", "observations": [{"kind": "context", "title": "a"', TivOutput)
    with pytest.raises(BadOutput):
        parse_strict('{"explanation": "ok", "observations": [], "decision": "quote"}', TivOutput)
    assert parse_strict('```json\n{"explanation": "ok", "observations": []}\n```', TivOutput).explanation == "ok"


@pytest.mark.parametrize("key", list(AGENTS))
def test_schema_sent_to_lyzr_is_strict(key):
    """Walks the schema the SDK really sends: no $ref left, every object closed, every property required."""
    from lyzr.structured import ResponseSchemaBuilder

    def walk(node):
        if isinstance(node, dict):
            assert "$ref" not in node
            if node.get("type") == "object":
                assert node["additionalProperties"] is False
                assert set(node["required"]) == set(node["properties"])
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(ResponseSchemaBuilder.to_json_schema(AGENTS[key].output)["json_schema"]["schema"])
