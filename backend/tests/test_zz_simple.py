"""Stopping early on files that are not insurance, and the "needs your action" list."""
import io

from tests.conftest import SAMPLES


def pdf(*lines):
    from reportlab.pdfgen import canvas
    out = io.BytesIO()
    c = canvas.Canvas(out)
    for i, line in enumerate(lines):
        c.drawString(72, 740 - 20 * i, line)
    c.save()
    return out.getvalue()


def send(flow, name, content):
    r = flow.c["assistant"].post("/api/submissions", data={"broker": "Test Broker"}, files=[("files", (name, content))])
    assert r.status_code == 201, r.text
    return flow.wait(r.json()["id"])


def step(d, who):
    """The list's own answer for one submission and one person."""
    from sqlalchemy import select

    from app.db import SessionLocal
    from app.models import Submission, User
    from app.worklist import next_step
    with SessionLocal() as db:
        return next_step(db, db.get(Submission, d["id"]), db.scalar(select(User).where(User.email == f"{who}@tarnfield.example")))


def test_a_file_that_is_not_insurance_stops_after_one_call(flow, stub):
    before = len(stub.calls)
    d = send(flow, "Trading_Guide.pdf", pdf("Forex and Copy Trading Guide", "Chapter one is about currency pairs."))
    assert [k for k, _ in stub.calls[before:]] == ["Extraction"]
    assert (d["stage"], d["assessment"]["status"]) == ("wrong_documents", "wrong_documents")
    assert "Trading_Guide.pdf does not look like an insurance document" in d["assessment"]["error"]
    assert not d["findings"] and not d["clarifications"] and d["recommendation"] is None  # nothing is "missing", nobody is asked
    assert not any(o["allowed"] for o in d["decision_options"]["options"].values())
    assert step(d, "imani")["action"] == "Add the right documents" and not step(d, "noor")["yours"]
    folder = next(SAMPLES.glob("1-*"))
    files = [("files", (f.name, f.read_bytes())) for f in sorted(folder.iterdir())]
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/documents", files=files).status_code == 200
    d = flow.wait(d["id"])
    assert d["assessment"]["status"] == "complete" and d["findings"] and d["stage"] != "wrong_documents"


def test_an_unfamiliar_form_with_real_values_is_not_stopped(flow, stub):
    d = send(flow, "Odd_Form.pdf", pdf("Quotation enquiry", "Applicant name: Example Bakery LLC"))
    assert d["fields"] and d["assessment"]["status"] != "wrong_documents" and d["findings"]


def test_a_failed_reading_is_never_called_not_insurance(flow, stub):
    stub.override["Extraction"] = lambda m: 402
    d = send(flow, "Trading_Guide.pdf", pdf("Forex and Copy Trading Guide", "A second edition."))
    assert d["stage"] == "processing_failed"
    assert step(d, "imani")["action"] == "Run the assessment again"


def test_the_list_follows_the_work_from_person_to_person(flow, stub):
    d = flow.submit("3")
    assert step(d, "theo") | {"why": ""} == {"yours": True, "action": "Refer it", "why": "", "section": "decision"}
    assert not step(d, "noor")["yours"]
    assert flow.decide(d, "underwriter", "refer").status_code == 201
    assert step(d, "theo")["action"] == "Waiting for a Senior Underwriter"
    mine = step(d, "renata")
    assert mine["yours"] and mine["action"] == "Decide on this referral" and "Theo" in mine["why"]
    assert flow.decide(d, "senior", "decline").status_code == 201
    for who in ("underwriter", "senior"):
        w = flow.c[who].get("/api/my-work").json()
        assert d["id"] not in [r["id"] for r in w["yours"] + w["waiting"]]


def test_the_list_says_why_the_value_needs_a_person(flow, stub):
    d = flow.submit("2")
    s = step(d, "imani")
    assert s["yours"] and "$9,600,000" in s["why"] and "$13,600,000" in s["why"]
    assert not step(d, "noor")["yours"]


def test_work_above_a_persons_authority_is_offered_as_a_referral(flow, stub):
    d = flow.submit("5")
    assert step(d, "theo")["action"] == "Refer it" and "Chief Underwriting Officer" in step(d, "theo")["why"]
    assert step(d, "callum")["action"] == "Make a decision"
    assert not step(d, "imani")["yours"]
    people = {u["name"]: u["id"] for u in flow.c["underwriter"].get("/api/underwriters").json()}
    renata = next(v for k, v in people.items() if k.startswith("Renata"))
    flow.c["assistant"].post(f"/api/submissions/{d['id']}/assign", json={"user_id": renata})
    assert step(d, "callum")["action"].startswith("Waiting for Renata")


def test_an_outsider_cannot_read_the_list(clients):
    from fastapi.testclient import TestClient

    from app.main import app
    assert TestClient(app).get("/api/my-work").status_code == 401
