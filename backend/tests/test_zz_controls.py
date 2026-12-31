"""Other ways around the same controls, found while fixing the gaps in test_zz_review_gaps.py."""
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.agents.pipeline import separate_rows
from app.documents.evidence import read_date, read_money, read_year
from scripts import generate_samples as g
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


@pytest.mark.parametrize("written,value", [
    ("$5,000,000 per occurrence", 5_000_000), ("$1M each occurrence", 1_000_000), ("5 million CSL", 5_000_000), ("$1,000,000 / $2,000,000", None),
    ("$2,000,000 for 2 locations", None), ("see note 5", None), ("Included", None), ("5 to 6", None)])
def test_amounts_with_words(written, value):
    assert read_money(written) == value


def test_oldest_year_wins():
    written = ("1974 (renovated 2015)", "2015, original 1974", "c. 1974", "1998", "the seventies", "19745")
    assert [read_year(x) for x in written] == [1974, 1974, 1974, 1998, None, None]


@pytest.mark.parametrize("column,text", [(6, "the seventies"), (8, "to be advised")])
def test_text_that_cannot_be_read_blocks_quote_and_decline_but_not_refer(flow, column, text):
    s = scenario()
    s["locs"][1] = (*s["locs"][1][:column], text, *s["locs"][1][column + 1:])
    book = workbook(s["name"], [[0 if x == text and column == 8 else x for x in r] for r in s["locs"]])[0]
    if column == 8:  # the helper adds the columns up, so put the words in afterwards
        import io
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(book))
        wb.active.cell(row=6, column=9, value=text)
        buf = io.BytesIO()
        wb.save(buf)
        book = buf.getvalue()
    d = send(flow, s, book)
    f = next(f for f in d["findings"] if f["unread"])
    assert f["colour"] == "YELLOW" and text in f["explanation"] and "do not give" not in f["explanation"]
    verify_at(flow, d, "underwriter", 1_000_000)
    for outcome in ("quote", "decline"):
        r = flow.decide(d, "underwriter", outcome)
        assert r.status_code == 403 and "Could not be read" in r.json()["detail"]
    assert flow.c["underwriter"].post(f"/api/findings/{f['id']}/override", json={"colour": "GREEN", "reason": WHY}).status_code == 409
    assert flow.decide(d, "underwriter", "refer").status_code == 201


def test_correcting_an_unread_year_clears_the_block(flow):
    s = scenario()
    s["locs"][1] = (*s["locs"][1][:6], "nineties", *s["locs"][1][7:])
    d = send(flow, s)
    f = next(f for f in d["fields"] if f["value"] == "nineties")
    assert flow.c["assistant"].post(f"/api/fields/{f['id']}/correct", json={"value": "1995", "reason": WHY}).status_code == 200
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    d = flow.wait(d["id"])
    assert not [f for f in d["findings"] if f["unread"]] and flow.decide(d, "underwriter", "quote").status_code == 201


def test_unread_claim_amount_blocks_and_does_not_hide_a_large_claim(flow, monkeypatch):
    usd = g.usd
    monkeypatch.setattr(g, "usd", lambda n: "pending" if n == 777 else usd(n))
    s = scenario()
    s["claims"] = [("BO-1", "2024-03-14", "Property", "Water damage", "Open", 777, 0)]
    d = send(flow, s)
    assert any(f["unread"] and "pending" in f["explanation"] for f in d["findings"])
    assert flow.decide(d, "underwriter", "quote").status_code == 403
    s["claims"].append(("BO-2", "2024-05-01", "Property", "Fire", "Closed", 400_000, 0))
    d = send(flow, s)
    assert "CLM-104" in exceptions(d) and any(f["unread"] for f in d["findings"])


@pytest.mark.parametrize("written,value", [
    ("2012-03-14", date(2012, 3, 14)), ("2012-03-14 00:00:00", date(2012, 3, 14)), ("03/14/2012", date(2012, 3, 14)), ("3/4/12", date(2012, 3, 4)),
    ("03-14-2012", date(2012, 3, 14)), ("March 14, 2012", date(2012, 3, 14)), ("Mar. 14, 2012", date(2012, 3, 14)), ("14 March 2012", date(2012, 3, 14)),
    ("March 2012", date(2012, 3, 31)), ("2012", date(2012, 12, 31)), ("last spring", None), ("13/14/2012", None), ("", None)])
def test_dates(written, value):
    assert read_date(written) == value


def test_claim_with_an_unread_date_is_counted_and_said_so(flow):
    s = scenario()
    s["claims"] = [("BO-1", "03/14/2012", "Property", "Water damage", "Closed", 5_000, 0), ("BO-2", "14.March?", "Property", "Fire", "Closed", 5_000, 0)]
    f = next(f for f in send(flow, s)["findings"] if f["criterion"] == "Claim count (five years)")
    assert "1 claim(s) in the last five years" in f["explanation"] and 'BO-2 ("14.March?")' in f["explanation"]


def test_us_effective_date_sets_priority(flow):
    from datetime import timedelta
    soon = (date.today() + timedelta(days=10)).strftime("%m/%d/%Y")
    d = send(flow, {**scenario(), "effective": soon})
    assert any("Cover is due to start" in r for r in d["assessment"]["priority_reasons"])


def cells(row, *names):
    return [SimpleNamespace(name=n, source_ref=f"D2:S!{'ABCDEF'[i]}{row}") for i, n in enumerate(names)]


def numbered(groups):
    out = {}
    for number, _, item in separate_rows(groups):
        out.setdefault(number, set()).add(item.source_ref)
    return out


def test_rows_that_cite_different_cells_stay_separate():
    a, b = cells(5, "address", "building_value"), cells(6, "address", "building_value")
    want = {"1": {"D2:S!A5", "D2:S!B5"}, "1.2": {"D2:S!A6", "D2:S!B6"}}
    assert numbered([("1", a), ("1", b)]) == want
    assert numbered([("1", a + b)]) == want  # merged by the agent
    assert numbered([("1", a), ("1", a)]) == {"1": want["1"]}  # the same row twice is one row
    assert numbered([("1", a[:1]), ("1", a[1:])]) == {"1": want["1"]}  # one row in two pieces
    assert set(numbered([("1", a), ("1", b), ("1.2", cells(7, "address"))])) == {"1", "1.2", "1.3"}  # 1.2 is already in the document


def test_claim_over_two_rows_is_one_claim_with_the_amounts_added(flow):
    s = scenario()
    s["claims"] = [("BO-1", "2024-03-14", "Property", "Fire, building", "Closed", 150_000, 0), ("BO-1", "2024-03-14", "Property", "Fire, contents", "Closed", 140_000, 0)]
    d = send(flow, s)
    by = {f["rule_code"]: f for f in d["findings"]}
    assert "$290,000 over 2 rows" in by["CLM-104"]["explanation"] and by["CLM-104"]["is_exception"]
    assert "1 claim(s)" in next(f for f in d["findings"] if f["criterion"] == "Claim count (five years)")["explanation"]
    assert len(d["claims"]) == 2  # both rows are kept


def test_integrity_check_notices_a_changed_file(flow, clients, database):
    did = flow.submit("1")["documents"][0]["id"]
    before = clients["admin"].get("/api/audit/verify").json()
    assert before["valid"] and before["files"] >= 4
    with database.begin() as c:  # what somebody with full control of the database could do
        content = c.execute(text("SELECT content FROM documents WHERE id = :i"), {"i": did}).scalar()
        c.execute(text("ALTER TABLE documents DISABLE TRIGGER USER"))
        c.execute(text("UPDATE documents SET content = 'changed' WHERE id = :i"), {"i": did})
    try:
        after = clients["admin"].get("/api/audit/verify").json()
        assert not after["valid"] and f"document {did}" in after["problem"]
    finally:
        with database.begin() as c:
            c.execute(text("UPDATE documents SET content = :c WHERE id = :i"), {"c": content, "i": did})
            c.execute(text("ALTER TABLE documents ENABLE TRIGGER USER"))


def fail_on(stub, word):
    """Lyzr ran out of credits partway: only calls about this document fail."""
    from tests.stub_lyzr import extraction
    stub.override["Extraction"] = lambda m: 402 if word in m.split("\n", 1)[0] else extraction(m)


@pytest.mark.parametrize("word", ["Application", "Schedule"])
def test_a_file_that_was_not_read_is_never_called_missing(flow, stub, word):
    fail_on(stub, word)
    d = flow.submit("1")
    assert d["assessment"]["status"] == "partial"
    for f in d["findings"]:
        said = f"{f['criterion']} {f['explanation']}".lower()
        assert not any(w in said for w in ("missing", "not given", "does not state", "do not give", "no document", "were found")), said
    assert any(f["unread"] and word in f["criterion"] for f in d["findings"])
    assert not d["clarifications"] and d["recommendation"]["system_action"] == "run_again" and not d["recommendation"]["missing_information"]
    verify_at(flow, d, "underwriter", 1_000_000)
    for outcome in ("quote", "decline"):
        assert flow.decide(d, "underwriter", outcome).status_code == 403
    stub.override.clear()  # credits are back
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    again = flow.wait(d["id"])
    assert again["assessment"]["status"] == "complete" and not any(f["unread"] for f in again["findings"])


def test_incomplete_run_keeps_the_good_draft_and_adds_none(flow, stub):
    d = flow.submit("4")
    good = [c["id"] for c in d["clarifications"] if c["status"] == "pending_approval"]
    fail_on(stub, "Application")
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    after = flow.wait(d["id"])
    assert len(good) == 1 and [c["id"] for c in after["clarifications"] if c["status"] == "pending_approval"] == good


def test_really_missing_is_still_said_when_every_file_was_read(flow):
    d = flow.submit("4")
    assert any("missing" in f["explanation"].lower() for f in d["findings"]) and d["clarifications"]


def test_agent_cannot_doubt_a_state_the_guide_lists(flow, stub):
    """Seen live on GPT-5.2: the agent said Ohio was not in the guide's list. It is."""
    from tests.stub_lyzr import ANSWERS

    def doubtful(m):
        out = ANSWERS["Appetite"](m)
        ref = out["locations"][0]["evidence_refs"][:1]
        out["triggered_rules"] = [{"rule_code": c, "explanation": "Doubt.", "evidence_refs": ref} for c in ("GEO-301", "IND-301")]
        return out
    stub.override["Appetite"] = doubtful
    d = flow.submit("1")
    codes = [f["rule_code"] for f in d["findings"] if f["origin"] == "agent:appetite"]
    assert codes == ["IND-301"]  # a doubt that needs judgement still reaches a person


def test_agents_are_loaded_from_the_gitagent_files(tmp_path):
    import shutil

    from app.agents.definitions import AGENTS, COMMON, ROOT, load
    assert list(AGENTS) == ["extraction", "validation", "tiv", "appetite", "risk", "summary"]
    assert "You prepare work for people. Never approve, quote, decline, bind" in COMMON
    copy = tmp_path / "gitagent"
    shutil.copytree(ROOT, copy)
    rules = copy / "agents" / "tiv" / "RULES.md"
    rules.write_text(rules.read_text(encoding="utf-8") + "- One more rule.\n", encoding="utf-8")
    changed, _ = load(copy)
    assert changed["tiv"].instructions.endswith("- One more rule.")
    assert [k for k in AGENTS if changed[k].version != AGENTS[k].version] == ["tiv"]  # an edit is always visible
    rules.write_text("# Instructions\n", encoding="utf-8")
    with pytest.raises(ValueError, match="RULES.md"):
        load(copy)


def test_audit_says_which_agent_version_ran(flow):
    from app.agents.definitions import AGENTS
    from app.db import SessionLocal
    from app.models import AuditEvent
    sid = flow.submit("1")["id"]
    with SessionLocal() as db:
        seen = {e.data["agent_version"] for e in db.query(AuditEvent).filter_by(submission_id=sid) if "agent_version" in (e.data or {})}
    assert seen == {a.version for a in AGENTS.values()}


def test_no_quote_or_decline_until_the_appetite_check_finishes(flow, stub):
    """An exception nobody looked for must not be quoted by mistake. Referring is always safe."""
    stub.override["Appetite"] = lambda m: 402
    d = flow.submit("1")
    verify_at(flow, d, "underwriter", 1_000_000)
    options = flow.get(d)["decision_options"]["options"]
    for outcome in ("quote", "decline"):
        assert "appetite check did not finish" in options[outcome]["reason"]
        assert flow.decide(d, "underwriter", outcome).status_code == 403
    assert options["refer"]["allowed"]
    stub.override.clear()  # credits are back
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    new = flow.wait(d["id"])
    flow.verify(new)
    assert flow.decide(new, "underwriter", "quote").status_code == 201


def test_reading_files_never_holds_up_other_people(flow, monkeypatch):
    """Reading a scan can take a minute on a small server. Nobody else's sign-in or decision may wait for it."""
    from sqlalchemy import text

    from app import intake
    from tests.conftest import SAMPLES
    from app.db import engine
    free, parse = [], intake.parse

    def watched(kind, content):
        with engine.connect() as c:
            free.append(c.execute(text("SELECT pg_try_advisory_xact_lock(740011)")).scalar())  # the audit log's lock
        return parse(kind, content)
    monkeypatch.setattr(intake, "parse", watched)
    d = flow.submit("2", only=".xlsx")
    r = flow.c["assistant"].post(f"/api/submissions/{d['id']}/documents", files=[("files", (f.name, f.read_bytes())) for f in sorted(
        next(SAMPLES.glob("2-*")).glob("*.pdf"))])
    assert r.status_code == 200
    flow.wait(d["id"])
    assert len(free) == 4 and all(free)
