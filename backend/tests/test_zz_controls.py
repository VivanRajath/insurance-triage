"""Other ways around the same controls, found while fixing the gaps in test_zz_review_gaps.py."""
from tests.test_zz_review_gaps import exceptions, scenario, send, workbook  # noqa: F401

WHY = "Checked against the documents"
MONEY = {"building_value": 1_000_000, "contents_value": 1_000_000, "business_income_value": 1_000_000, "stated_total": 3_000_000}


def verify_at(flow, d, who, amount):
    lines = [{"label": f"Location {b['location_no']}", "amount": str(amount)} for b in d["tiv"]["breakdown"]]
    return flow.c[who].post(f"/api/submissions/{d['id']}/tiv-verification", json={"lines": lines, "reason": WHY}).json()


def test_lower_tiv_counts_once_the_higher_authority_verifies_it(flow):
    d = flow.submit("5")
    assert verify_at(flow, d, "underwriter", 3_000_000)["required_role"] == "Chief Underwriting Officer"
    seen = flow.get(d)
    entry = [e for e in flow.c["underwriter"].get(f"/api/submissions/{d['id']}/audit").json() if e["event"] == "tiv.verified"][-1]
    block = flow.decide(d, "underwriter", "quote")
    assert block.status_code == 403
    # the screen, the audit entry and the block say the same thing
    assert seen["tiv"]["required_role"] == entry["data"]["required_role"] == "Chief Underwriting Officer"
    assert "$72,500,000" in seen["tiv"]["authority_reason"]
    assert seen["tiv"]["authority_reason"] in entry["summary"] and seen["tiv"]["authority_reason"] == block.json()["detail"]
    assert verify_at(flow, d, "senior", 3_000_000)["required_role"] == "Chief Underwriting Officer"
    assert verify_at(flow, d, "cuo", 3_000_000)["required_role"] == "Underwriter"
    assert verify_at(flow, d, "underwriter", 2_000_000)["required_role"] == "Chief Underwriting Officer"  # a different figure


def test_correcting_values_and_running_again_cannot_lower_authority(flow):
    d, who = flow.submit("5"), flow.c["underwriter"]
    for f in d["fields"]:
        if f["name"] in MONEY or f["name"] == "total_insured_value":
            value = MONEY.get(f["name"], 3_000_000 * len(d["tiv"]["breakdown"]))
            assert who.post(f"/api/fields/{f['id']}/correct", json={"value": str(value), "reason": WHY}).status_code == 200
    assert who.post(f"/api/submissions/{d['id']}/assess").status_code == 200
    d = flow.wait(d["id"])
    assert float(d["tiv"]["schedule_calculated_tiv"]) == 9_000_000
    assert flow.decide(d, "underwriter", "quote").status_code == 403
