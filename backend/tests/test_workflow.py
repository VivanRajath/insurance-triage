"""The whole journey through the real API, database, SDK and documents. Only the Lyzr server is a stub."""
import io

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.models import IMMUTABLE_TABLES


def colours(d):
    return {f["colour"] for f in d["findings"]}


@pytest.fixture(scope="module")
def runs(flow):
    return {n: flow.submit(n) for n in "12345"}


def test_scenario_1_is_clean(runs, flow):
    d = runs["1"]
    assert d["assessment"]["status"] == "complete", d["assessment"]["error"]
    assert colours(d) == {"GREEN"}, [f for f in d["findings"] if f["colour"] != "GREEN"]
    assert (d["business_name"], d["tiv"]["state"], d["tiv"]["required_role"]) == ("Bluestem Office Partners LLC", "reconciled", "Underwriter")
    assert d["recommendation"]["system_action"] == "underwriter_review" and not d["mandatory_referral"]
    assert flow.decide(d, "assistant", "quote").status_code == 403
    assert flow.decide(d, "admin", "quote").status_code == 403
    assert flow.decide(d, "underwriter", "quote").status_code == 201
    assert flow.get(d)["stage"] == "decided"
    assert flow.decide(d, "senior", "decline").status_code == 403
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 409


def test_every_value_and_finding_has_a_resolvable_source(runs):
    for d in runs.values():
        assert d["fields"]
        for f in d["fields"]:
            assert f["ref"] in d["sources"], f
            s = d["sources"][f["ref"]]
            assert (s["page"] and s["bbox"]) or (s["sheet"] and s["cell"])
        for f in d["findings"]:
            assert all(r in d["sources"] for r in f["evidence"])
        assert all(e["live"] is False for e in d["executions"])  # stub runs are never labelled as Lyzr
        assert {e["agent_key"] for e in d["executions"]} == {"extraction", "validation", "tiv", "appetite", "risk", "summary"}
        assert all(p["text"] != "bogus" for p in d["recommendation"]["key_points"])


def test_scenario_2_tiv_conflict_needs_a_person(runs, flow):
    d = runs["2"]
    assert d["tiv"]["state"] == "verification_required" and d["tiv"]["required_role"] is None
    kinds = {i["kind"] for i in d["tiv"]["discrepancies"]}
    assert {"conflicting_value", "duplicate_location"} <= kinds
    assert d["tiv"]["application_tiv"] == "9600000.00" and d["tiv"]["schedule_calculated_tiv"] == "13600000.00"
    r = flow.decide(d, "cuo", "quote")
    assert r.status_code == 403 and "not verified" in r.json()["detail"]
    short = {"lines": [{"label": "x", "amount": "1"}], "reason": "Checked against the schedule"}
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/tiv-verification", json=short).status_code == 400
    assert flow.c["admin"].post(f"/api/submissions/{d['id']}/tiv-verification", json=short).status_code == 403
    assert flow.verify(d).json() == {"verified_tiv": "13600000.00", "required_role": "Senior Underwriter"}
    assert flow.decide(d, "underwriter", "quote").status_code == 403
    assert flow.decide(d, "senior", "quote").status_code == 201


def test_scenario_3_exception_must_be_referred(runs, flow):
    d = runs["3"]
    assert d["mandatory_referral"] and d["recommendation"]["system_action"] == "mandatory_referral"
    codes = {f["rule_code"] for f in d["findings"] if f["is_exception"]}
    assert {"IND-301", "CON-201", "PRP-102", "PRP-202", "GLX-102", "GLX-104", "GLX-202", "CLM-104"} <= codes
    assert d["tiv"]["required_role"] == "Underwriter"  # value alone would allow it; the exception does not
    for who in ("underwriter", "senior", "cuo"):
        assert flow.decide(d, who, "quote").status_code == 403
        assert flow.decide(d, who, "decline").status_code == 403
    exc = next(f for f in d["findings"] if f["is_exception"])
    body = {"colour": "GREEN", "reason": "I believe this is fine"}
    assert flow.c["senior"].post(f"/api/findings/{exc['id']}/override", json=body).status_code == 409
    assert flow.decide(d, "underwriter", "refer").status_code == 201
    assert flow.get(d)["stage"] == "referred"
    assert flow.decide(d, "underwriter", "decline").status_code == 403
    assert flow.decide(d, "senior", "decline").status_code == 201
    assert [x["outcome"] for x in flow.get(d)["decisions"]] == ["refer", "decline"]


def test_scenario_4_missing_information_and_clarification(runs, flow):
    d = runs["4"]
    by = {f["criterion"]: f for f in d["findings"]}
    assert by["Claims history for five years"]["colour"] == "YELLOW"
    assert by["Fire protection – Location 2"]["colour"] == "YELLOW"
    assert by["Claim count (five years)"]["colour"] == "YELLOW"  # no document is not "no claims"
    c, a, url = d["clarifications"][0], flow.c["assistant"], "/api/clarifications"
    assert c["status"] == "pending_approval"
    assert a.post(f"{url}/{c['id']}/sent").status_code == 409  # cannot be sent before approval
    text_ = {"subject": "Information needed", "body": "Please send the loss runs."}
    assert a.post(f"{url}/{c['id']}/revise", json=text_).json() == {"revision": 2}
    assert a.post(f"{url}/{c['id']}/approve", json={"revision": 1}).status_code == 409  # stale text
    assert flow.c["admin"].post(f"{url}/{c['id']}/approve", json={"revision": 2}).status_code == 403
    assert a.post(f"{url}/{c['id']}/approve", json={"revision": 2}).status_code == 200
    a.post(f"{url}/{c['id']}/revise", json=text_)
    assert a.post(f"{url}/{c['id']}/sent").status_code == 409  # editing withdraws the approval
    assert a.post(f"{url}/{c['id']}/approve", json={"revision": 3}).status_code == 200
    assert a.post(f"{url}/{c['id']}/sent").status_code == 200
    assert flow.get(d)["stage"] == "awaiting_information"


def test_scenario_5_needs_cuo(runs, flow):
    d = runs["5"]
    assert d["tiv"]["required_role"] == "Chief Underwriting Officer"
    assert flow.decide(d, "senior", "quote").status_code == 403
    assert flow.decide(d, "cuo", "quote").status_code == 201


def test_correction_creates_a_new_version_and_keeps_the_referral(flow):
    d = flow.submit("6")  # frame building in a referral state
    assert {"CON-202", "GEO-201"} <= {f["rule_code"] for f in d["findings"] if f["is_exception"]}
    f = next(f for f in d["fields"] if f["name"] == "construction" and f["value"] == "Frame")
    r = flow.c["assistant"].post(f"/api/fields/{f['id']}/correct", json={"value": "Steel frame", "reason": "Broker confirmed by phone"})
    assert r.status_code == 200
    assert flow.get(d)["needs_reassessment"]
    assert flow.decide(d, "underwriter", "refer").status_code == 403  # findings are out of date
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    new = flow.wait(d["id"])
    assert [r["version"] for r in new["runs"]] == [1, 2]
    fixed = next(x for x in new["fields"] if x["name"] == "construction" and x["entity_no"] == f["entity_no"])
    assert (fixed["value"], fixed["verification"]) == ("Steel frame", "human_corrected")
    assert "CON-202" not in {x["rule_code"] for x in new["findings"] if x["is_exception"]}
    assert any(x["criterion"].startswith("Earlier exception") and x["colour"] == "GREY" for x in new["findings"])
    assert new["mandatory_referral"]
    old = flow.c["underwriter"].get(f"/api/submissions/{d['id']}?assessment_id={d['assessment']['id']}").json()
    assert [x["id"] for x in old["findings"]] == [x["id"] for x in d["findings"]]  # version 1 is untouched


@pytest.mark.parametrize("agent", ["Validation", "TIV", "Appetite", "Risk", "Summary"])
def test_agent_failure_is_never_green(flow, stub, agent):
    stub.override[agent] = lambda m: "this is not json"
    d = flow.submit("1")
    assert d["assessment"]["status"] == "partial"
    bad = [e for e in d["executions"] if e["status"] == "failed"]
    assert len(bad) == 1 and len(bad[0]["attempts"]) == 2
    if agent != "Summary":  # the summary only describes findings that were already made
        assert "GREEN" not in colours(d)
        assert d["tiv"]["required_role"] is None


def test_extraction_failure_and_auth_failure(flow, stub):
    stub.override["Extraction"] = lambda m: 401
    d = flow.submit("1")
    assert d["assessment"]["status"] == "failed" and d["stage"] == "processing_failed"
    assert all(len(e["attempts"]) == 1 for e in d["executions"])  # a bad key is not retried
    assert flow.decide(d, "underwriter", "quote").status_code == 403


def test_invented_values_and_sources_are_caught(flow, stub):
    from tests.stub_lyzr import extraction

    def lie(msg):
        out = extraction(msg)
        for f in out["fields"]:
            if f["name"] == "total_insured_value" and out["document_type"] == "application":
                f["value"] = "$1,000,000"
            if f["name"] == "fein":
                f["source_ref"] = "D1:p99:l99"
        return out
    stub.override["Extraction"] = lie
    d = flow.submit("1")
    status = {f["name"]: f["verification"] for f in d["fields"] if f["entity"] == "business" and f["name"] in ("fein", "total_insured_value")
              and f["document"].endswith("Application.pdf")}
    assert status == {"fein": "source_not_found", "total_insured_value": "unmatched"}
    assert d["tiv"]["state"] == "verification_required"


def test_no_key_means_not_configured(flow, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "lyzr_api_key", "")
    d = flow.submit("1")
    assert d["assessment"]["status"] == "failed" and not d["fields"] and not d["findings"]
    assert {e["status"] for e in d["executions"]} == {"not_configured"}


def test_uploads(flow, clients):
    d = flow.submit("1", only="Application")
    app_pdf = next(x for x in d["documents"])
    content = clients["assistant"].get(f"/api/documents/{app_pdf['id']}/file").content
    r = clients["assistant"].post(f"/api/submissions/{d['id']}/documents", files=[("files", ("copy.pdf", content))])
    assert r.json() == {"added": [], "duplicates": ["copy.pdf"]}
    r = clients["assistant"].post("/api/submissions", data={"broker": "Test"}, files=[("files", ("x.exe", b"MZ123"))])
    assert r.status_code == 415
    r = clients["assistant"].post("/api/submissions", data={"broker": "Test"}, files=[("files", ("bad.pdf", b"%PDF-1.4 broken"))])
    broken = flow.wait(r.json()["id"])
    assert broken["documents"][0]["parse_status"] == "failed" and broken["assessment"]["status"] == "failed"
    assert clients["admin"].post("/api/submissions", data={"broker": "Test"}, files=[("files", ("a.pdf", io.BytesIO(content)))]).status_code == 403


def test_sign_in_required(clients):
    from fastapi.testclient import TestClient

    from app.main import app
    anon = TestClient(app)
    for path in ("/api/submissions", "/api/dashboard", "/api/documents/1/file", "/api/audit", "/api/guides"):
        assert anon.get(path).status_code == 401
    assert anon.post("/api/auth/login", json={"email": "theo@tarnfield.example", "password": "wrong"}).status_code == 401


def test_guide_versions(flow, clients, runs):
    admin = clients["admin"]
    assert clients["cuo"].post("/api/guides/draft").status_code == 403
    v1 = admin.get("/api/guides").json()["versions"][-1]
    gid = admin.post("/api/guides/draft").json()["id"]
    rule = next(r for r in admin.get(f"/api/guides/{gid}").json()["rules"] if r["code"] == "CLM-101")
    body = {k: rule[k] for k in ("title", "text", "outcome", "active")}
    assert admin.put(f"/api/guides/{gid}/rules/{rule['id']}", json={**body, "value": "many"}).status_code == 400
    assert admin.put(f"/api/guides/{gid}/rules/{rule['id']}", json={**body, "value": 0}).status_code == 200
    hidden = {**v1["settings"], "colours": {**v1["settings"]["colours"], "refer": "GREEN"}}
    assert admin.put(f"/api/guides/{gid}/settings", json={"settings": hidden}).status_code == 400
    assert admin.post(f"/api/guides/{gid}/publish").status_code == 200
    assert admin.put(f"/api/guides/{gid}/rules/{rule['id']}", json={**body, "value": 9}).status_code == 409
    d = flow.submit("1")
    assert d["assessment"]["guide_version"] == 2
    assert next(f for f in d["findings"] if f["criterion"].startswith("Claim count"))["colour"] == "GREY"
    assert flow.get(runs["1"])["assessment"]["guide_version"] == 1


def test_history_is_immutable(runs, database, clients):
    question = {"question": "How many submissions are there?", "conversation": "7c1f4c8e-8f0e-4c53-9b0a-0f8f6d1f1a11"}
    assert clients["underwriter"].post("/api/ask", json=question).status_code == 200  # so that its table has a row to protect
    with database.connect() as c:
        for table in IMMUTABLE_TABLES:
            assert c.execute(text(f"SELECT count(*) FROM {table}")).scalar() > 0, table
            for sql in (f"UPDATE {table} SET id = id", f"DELETE FROM {table}", f"TRUNCATE {table} CASCADE"):
                with pytest.raises(DBAPIError, match="append-only"):
                    c.execute(text(sql))
                c.rollback()
        with pytest.raises(DBAPIError, match="published guide"):
            c.execute(text("UPDATE appetite_rules SET value = '5'"))
        c.rollback()
    r = clients["admin"].get("/api/audit/verify").json()
    assert r["valid"] and r["checked"] > 100


def test_audit_trail_tells_the_story(runs, flow):
    events = [e["event"] for e in flow.c["underwriter"].get(f"/api/submissions/{runs['3']['id']}/audit").json()]
    story = ["submission.received", "document.received", "assessment.started", "agent.succeeded", "extraction.completed", "rules.evaluated",
             "recommendation.created", "assessment.completed", "decision.recorded"]
    assert [events.index(e) for e in story] == sorted(events.index(e) for e in story)


def test_dashboard_and_documents(runs, clients):
    d = clients["underwriter"].get("/api/dashboard").json()
    assert d["total"] >= 5 and d["avg_preparation_seconds"] > 0 and d["decided"] >= 4
    docs = {x["kind"]: x["id"] for x in runs["2"]["documents"]}
    assert clients["underwriter"].get(f"/api/documents/{docs['pdf']}/pages/1.png").content[:4] == b"\x89PNG"
    assert clients["underwriter"].get(f"/api/documents/{docs['pdf']}/pages/99.png").status_code == 404
    assert clients["underwriter"].get(f"/api/documents/{docs['xlsx']}/sheets").json()[0]["sheet"] == "Schedule of Values"


def test_a_gap_in_one_document_is_not_missing_information(flow, stub):
    """Live models list everything a broker note leaves out. Only facts no document states are gaps."""
    import tests.stub_lyzr as s

    def noisy(m):
        out = s.extraction(m)
        out["missing_fields"] = [{"field": n, "reason": "Not stated"} for n in ("fein", "Annual revenue", "Paid (claims 1)")]
        return out
    stub.override["Extraction"] = noisy
    d = flow.submit("1")
    assert not [f["criterion"] for f in d["findings"] if f["colour"] == "YELLOW"]

    def without_fein(m):
        out = noisy(m)
        out["fields"] = [f for f in out["fields"] if f["name"] != "fein"]
        return out
    stub.override["Extraction"] = without_fein
    d = flow.submit("1")
    assert [f["criterion"] for f in d["findings"] if f["colour"] == "YELLOW"] == ["FEIN not given"]


def test_agent_cannot_reopen_settled_arithmetic(flow, stub):
    """Seen live: the agent said 1987 was before 1980. A doubt about wording must still be shown."""
    import tests.stub_lyzr as s

    def wrong(m):
        out = s.appetite(m)
        ref = out["locations"][0]["evidence_refs"][0]
        out["triggered_rules"] = [{"rule_code": c, "explanation": "Agent claim.", "evidence_refs": [ref]} for c in ("PRP-102", "CON-201")]
        return out
    stub.override["Appetite"] = wrong
    d = flow.submit("1")
    assert [f["rule_code"] for f in d["findings"] if f["criterion"].startswith("Possible exception")] == ["CON-201"]
