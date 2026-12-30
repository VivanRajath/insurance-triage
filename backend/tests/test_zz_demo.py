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
