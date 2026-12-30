"""The public demonstration: one-click sign-in, the daily limit and the saved agent replies."""
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def cfg(stub, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    return get_settings()


@pytest.fixture
def visitor(database):
    from app.main import app
    return TestClient(app)


def click(c, email):
    return c.post("/api/auth/demo-login", json={"email": email})


def test_one_click_is_off_by_default(database, visitor):
    assert click(visitor, "theo@tarnfield.example").status_code == 404
    assert visitor.get("/api/auth/demo-accounts").json()["one_click"] is False
    assert visitor.get("/api/auth/me").status_code == 401


def test_one_click_works_only_for_the_five_demo_users(cfg, visitor):
    from app.db import SessionLocal
    from app.models import User
    with SessionLocal() as db:
        if not db.query(User).filter_by(email="real.person@tarnfield.example").first():
            db.add(User(email="real.person@tarnfield.example", name="Real Person", password_hash="00$00",
                        role_id=db.query(User).filter_by(email="callum@tarnfield.example").one().role_id))
            db.commit()
    listed = visitor.get("/api/auth/demo-accounts").json()
    assert listed["one_click"] and len(listed["accounts"]) == 5
    assert click(visitor, "real.person@tarnfield.example").status_code == 403
    assert click(visitor, "nobody@tarnfield.example").status_code == 403
    assert visitor.get("/api/auth/me").status_code == 401
    for a in listed["accounts"]:
        assert click(visitor, a["email"]).status_code == 200
        assert visitor.get("/api/auth/me").json()["role_name"] == a["role"]


def started_today():
    from datetime import UTC, datetime

    from app.db import SessionLocal
    from app.models import Assessment
    with SessionLocal() as db:
        return db.query(Assessment).filter(Assessment.started_at >= datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)).count()


def test_daily_limit(cfg, flow, monkeypatch):
    from app.db import SessionLocal
    from app.models import Submission
    monkeypatch.setattr(cfg, "demo_max_runs_per_day", started_today() + 1)
    d = flow.submit("1")  # the last one allowed today
    with SessionLocal() as db:
        before = db.query(Submission).count()
    r = flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess")
    assert r.status_code == 429 and "today's are used" in r.json()["detail"]
    files = [("files", ("note.pdf", b"%PDF-1.4 not used", "application/pdf"))]
    monkeypatch.setattr(cfg, "demo_max_runs_per_day", 0)
    r = flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess")
    assert r.status_code == 429 and "switched off" in r.json()["detail"]
    r = flow.c["assistant"].post("/api/submissions", data={"broker": "Test Broker"}, files=files)
    assert r.status_code == 429
    with SessionLocal() as db:
        assert db.query(Submission).count() == before  # a refused upload leaves nothing behind
    monkeypatch.setattr(cfg, "demo_mode", False)
    assert flow.c["assistant"].post(f"/api/submissions/{d['id']}/assess").status_code == 200
    flow.wait(d["id"])


def test_samples_load_once_from_saved_live_replies(cfg, stub, clients, monkeypatch):
    """The figures are those in the README, which came from the live runs."""
    import json
    import time

    from app import demo
    from app.db import SessionLocal
    from app.models import AgentExecution, Assessment, Finding, Submission, TivCalculation
    monkeypatch.setattr(cfg, "demo_max_runs_per_day", 0)  # saved replies cost nothing, so the limit does not apply
    with SessionLocal() as db:  # other tests in this database upload the same files
        first = db.query(Submission).count() + 1
        monkeypatch.setattr(demo, "file_hashes", (lambda real, old: lambda f: real(f) if not old else ["not here yet"])(demo.file_hashes, first > 1))
    calls = len(stub.calls)
    demo.load_samples()

    def loaded(db):
        return db.query(Assessment).filter_by(trigger=demo.SAMPLE_TRIGGER).order_by(Assessment.id).all()
    for _ in range(300):
        with SessionLocal() as db:
            if all(a.status != "running" for a in loaded(db)):
                break
        time.sleep(0.1)
    with SessionLocal() as db:
        runs, got = loaded(db), []
        for a in runs:
            t = db.query(TivCalculation).filter_by(assessment_id=a.id).one()
            colours = [f.colour for f in db.query(Finding).filter_by(assessment_id=a.id) if f.is_exception]
            yellow = db.query(Finding).filter_by(assessment_id=a.id, colour="YELLOW").count()
            got.append((a.status, int(t.application_tiv), int(t.schedule_calculated_tiv), len(colours), yellow))
        assert got == [("complete", 8_450_000, 8_450_000, 0, 0), ("complete", 9_600_000, 13_600_000, 0, 2), ("complete", 6_900_000, 6_900_000, 8, 0),
                       ("complete", 4_150_000, 4_150_000, 0, 5), ("complete", 72_500_000, 72_500_000, 0, 0)]
        ex = db.query(AgentExecution).filter(AgentExecution.assessment_id.in_([a.id for a in runs])).all()
        assert len(ex) == 44 and all(e.recorded_at and e.platform == "lyzr" and e.started_at == e.recorded_at for e in ex)
        for a in runs:  # every finding the summary cites exists here
            sid = a.submission_id
            d = clients["underwriter"].get(f"/api/submissions/{sid}").json()
            ids = {f["id"] for f in d["findings"]}
            assert d["recommendation"]["key_points"] and all(set(p["finding_ids"]) <= ids for p in d["recommendation"]["key_points"])
        replies = {f.name: {(r["agent_key"], r["target"]): r for r in json.loads(f.read_text(encoding="utf-8"))} for f in sorted(demo.RECORDED.iterdir())}
        order = {a.id: i for i, a in enumerate(runs)}
        changed = {e.agent_key for e in ex if e.agent_key != "summary"
                   and e.input_sha256 != list(replies.values())[order[e.assessment_id]][(e.agent_key, e.target)]["input_sha256"]}
        # Each agent was asked exactly this in the live run. Only a newer guide, published by another test, may change the appetite question.
        assert changed == (set() if runs[0].guide_version.version == 1 else {"appetite"})
    assert len(stub.calls) == calls  # no agent was called
    monkeypatch.undo()
    demo.load_samples()  # a restart
    with SessionLocal() as db:
        assert len(loaded(db)) == 5


def test_saved_reply_is_refused_for_a_changed_document():
    from app.agents.definitions import AGENTS
    from app.agents.recorded import SavedReplies
    from app.demo import RECORDED
    r = SavedReplies(next(RECORDED.glob("1-*"))).run(AGENTS["extraction"], 'DOCUMENT D1: "other.pdf"', "D1")
    assert r.status == "failed" and r.output is None and "different text" in r.error
