"""Gaps found while reviewing commit 623ccc2. Each test states behaviour Dana asked for, or that README.md claims.

Every test here FAILS on that commit. Copy the file to backend/tests/ and run:
    pytest tests/test_zz_review_gaps.py
They use the same stub, API and database as the other tests, so no Lyzr key is needed.
"""
import copy
import io

import pytest
import xlsxwriter
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from scripts import generate_samples as g

HEAD = ["Loc No", "Address", "City", "State", "Occupancy", "Construction", "Year Built", "Sprinklered",
        "Building Value", "Contents Value", "Business Income", "Location Total"]


def scenario(key="1-clean-standard"):
    return copy.deepcopy(g.SCENARIOS[key])


def workbook(name, rows):
    """A schedule with a location total per row and a grand total."""
    buf, grand = io.BytesIO(), 0
    wb = xlsxwriter.Workbook(buf)
    ws = wb.add_worksheet("Schedule of Values")
    ws.write(0, 0, f"{name} - Statement of Values")
    ws.write_row(3, 0, HEAD)
    for r, row in enumerate(rows, 4):
        total = sum(row[8:11])
        grand += total
        ws.write_row(r, 0, [*row, total])
    ws.write_row(4 + len(rows), 10, ["Schedule TIV", grand])
    wb.close()
    return buf.getvalue(), grand


def send(flow, s, schedule=None, broker="Review Broker"):
    files = [("Application.pdf", g.application(s)), ("Schedule.xlsx", schedule or workbook(s["name"], s["locs"])[0]),
             ("Broker_Note.pdf", g.broker_note(s)), ("Loss_Run.pdf", g.loss_run(s))]
    r = flow.c["assistant"].post("/api/submissions", data={"broker": broker}, files=[("files", f) for f in files])
    assert r.status_code == 201, r.text
    return flow.wait(r.json()["id"])


def exceptions(d):
    return sorted({f["rule_code"] for f in d["findings"] if f["is_exception"]})


def test_one_person_cannot_lower_the_tiv_and_then_decide(flow):
    """Ironvale: every source agrees on $72.5M, which needs the CUO."""
    d = flow.submit("5")
    assert d["tiv"]["required_role"] == "Chief Underwriting Officer"
    lines = [{"label": f"Location {b['location_no']}", "amount": "3000000"} for b in d["tiv"]["breakdown"]]
    flow.c["underwriter"].post(f"/api/submissions/{d['id']}/tiv-verification", json={"lines": lines, "reason": "Adjusted after review"})
    assert flow.decide(d, "underwriter", "quote").status_code == 403


def test_every_building_counts_when_two_share_a_location_number(flow):
    s = scenario()
    rows = [(1, "410 Prairie Avenue, Bldg A", "Columbus", "OH", "Offices", "Reinforced concrete", 2006, "Yes", 4_200_000, 650_000, 400_000),
            (1, "410 Prairie Avenue, Bldg B", "Columbus", "OH", "Offices", "Reinforced concrete", 2008, "Yes", 3_000_000, 500_000, 200_000),
            (2, "88 Mill Street", "Dayton", "OH", "Offices", "Masonry non-combustible", 1998, "Yes", 2_600_000, 350_000, 250_000)]
    book, grand = workbook(s["name"], rows)
    s["app_tiv"] = grand
    d = send(flow, s, book)
    assert float(d["tiv"]["schedule_calculated_tiv"]) == grand == 12_150_000
    assert "conflicting_value" not in {i["kind"] for i in d["tiv"]["discrepancies"]}


@pytest.mark.parametrize("written", ["1974 (renovated 2015)", "1974/2015", "c. 1974"])
def test_old_building_is_an_exception_however_the_year_is_written(flow, written):
    s = scenario()
    s["locs"][1] = (*s["locs"][1][:6], written, *s["locs"][1][7:])
    d = send(flow, s)
    assert "PRP-102" in exceptions(d) and d["mandatory_referral"]


def test_high_limit_is_an_exception_when_words_follow_the_number(flow, monkeypatch):
    usd = g.usd
    monkeypatch.setattr(g, "usd", lambda n: "$5,000,000 per occurrence" if n == 5_000_000 else usd(n))
    d = send(flow, {**scenario(), "gl": (5_000_000, 2_000_000)})
    assert "GLX-102" in exceptions(d) and d["mandatory_referral"]


def test_us_dates_give_the_same_answer_as_iso_dates(flow):
    """Five claims, four of them more than eleven years old. Only one falls in the five-year window."""
    s = scenario()
    s["claims"] = [(f"BO-{1100 + i}", day, "Property", "Water damage", "Closed", 5_000, 0)
                   for i, day in enumerate(["03/14/2012", "05/02/2013", "07/09/2014", "01/20/2015", "03/14/2023"])]
    assert "CLM-102" not in exceptions(send(flow, s))


def test_request_sent_about_a_tiv_conflict_shows_as_waiting_for_the_broker(flow):
    d, a = flow.submit("2"), flow.c["assistant"]
    c = d["clarifications"][0]
    assert a.post(f"/api/clarifications/{c['id']}/approve", json={"revision": 1}).status_code == 200
    assert a.post(f"/api/clarifications/{c['id']}/sent").status_code == 200
    assert flow.get(d)["stage"] == "awaiting_information"


def test_same_insured_from_a_second_broker_is_flagged(flow):
    first = send(flow, {**scenario(), "note": ["First broker."]}, broker="Broker One")
    other = {**scenario(), "note": ["Second broker."], "effective": "2027-02-16", "loss_statement": "One loss."}
    other["locs"][0] = (*other["locs"][0][:4], "Offices", *other["locs"][0][5:])
    other["claims"] = [(*other["claims"][0][:3], "Burst pipe", *other["claims"][0][4:])]
    second = send(flow, other, broker="Broker Two")
    assert any(first["reference"] in f["explanation"] for f in second["findings"])


def test_original_documents_cannot_be_changed(flow, database):
    did = flow.submit("1")["documents"][0]["id"]
    with database.connect() as c, pytest.raises(DBAPIError):
        c.execute(text("UPDATE documents SET content = decode('00', 'hex') WHERE id = :i"), {"i": did})
