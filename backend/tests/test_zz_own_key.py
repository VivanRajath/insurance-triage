"""A person's own agent key: used for their runs only, checked first, and never stored."""
import os
import shutil
import subprocess

import pytest
from fastapi.testclient import TestClient

from tests.test_zz_platforms import PACKAGE, other  # noqa: F401

PG_DUMP = shutil.which("pg_dump") or os.environ.get("PG_DUMP", r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe")
SECRET = "sk-own-key-0123456789-do-not-store"


@pytest.fixture
def person(stub):
    from app.main import app
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "imani@tarnfield.example", "password": "test-password-1"}).status_code == 200
    return c


def add(c, platform="lyzr", key=SECRET, model=""):
    return c.post("/api/settings/agent-key", json={"platform": platform, "key": key, "model": model})


def submit(c, flow, scenario="1"):
    from tests.conftest import SAMPLES
    r = c.post("/api/submissions", data={"broker": "Test Broker"}, files=[
        ("files", (f.name, f.read_bytes())) for f in sorted(next(SAMPLES.glob(f"{scenario}-*")).iterdir())])
    return flow.wait(r.json()["id"]) if r.status_code == 201 else r


def test_the_key_is_used_and_never_stored(person, flow, stub, database):
    r = add(person)
    assert r.status_code == 200 and r.json()["ends_with"] == "tore" and SECRET not in r.text
    cookie = r.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=strict" in cookie and SECRET not in cookie
    before = len(stub.keys)
    d = submit(person, flow)
    assert d["assessment"]["status"] == "complete" and set(stub.keys[before:]) == {SECRET}
    assert person.post("/api/ask", json={"question": "How many submissions are there?", "conversation": "7c1f4c8e-8f0e-4c53-9b0a-0f8f6d1f1a12"}).status_code == 200
    url = database.url
    dump = subprocess.run([PG_DUMP, "-h", url.host, "-p", str(url.port), "-U", url.username, "--data-only", url.database], capture_output=True, check=True).stdout
    assert b"chose to use their own Lyzr key" in dump and SECRET.encode() not in dump


def test_the_servers_key_comes_back_when_it_is_removed(person, flow, stub):
    add(person)
    assert person.get("/api/system/status").json()["own_key"]
    assert person.delete("/api/settings/agent-key").status_code == 200
    assert person.get("/api/settings/agent-key").json()["own"] is None
    before = len(stub.keys)
    submit(person, flow)
    assert set(stub.keys[before:]) == {"stub-key"}


def test_nobody_else_can_use_it(person, flow, stub):
    add(person)
    sealed = person.cookies.get("tarnfield_agent_key")
    other_person = TestClient(person.app)
    other_person.post("/api/auth/login", json={"email": "theo@tarnfield.example", "password": "test-password-1"})
    other_person.cookies.set("tarnfield_agent_key", sealed, path="/api")
    assert other_person.get("/api/settings/agent-key").json()["own"] is None
    assert flow.c["assistant"].get("/api/settings/agent-key").json()["own"] is None  # the same account on another browser
    person.post("/api/auth/logout")
    assert not person.cookies.get("tarnfield_agent_key")
    assert add(TestClient(person.app)).status_code == 401


def test_a_wrong_key_is_refused_before_anything_runs(person):
    r = add(person, key="sk-wrong-0123456789")
    assert r.status_code == 400 and "did not accept" in r.json()["detail"] and "set-cookie" not in r.headers
    assert add(person, key="has a space in it").status_code == 400
    assert add(person, platform="unknown").status_code == 400
    assert add(person, model="openai/no-such-model").status_code == 400


def test_other_companies(person, flow, stub, other):  # noqa: F811
    from app.config import get_settings
    get_settings().agent_model = ""  # the server itself stays on Lyzr
    assert add(person, other.name, "wrong-key-0123456789").status_code == 400
    r = add(person, other.name, model="missing-model")
    assert r.status_code == 400 and "cannot use the model" in r.json()["detail"]
    assert add(person, other.name).status_code == 200
    before = len(stub.keys)
    d = submit(person, flow, "2")
    assert d["assessment"]["status"] == "complete" and {e["platform"] for e in d["executions"]} == {other.name}
    assert len(stub.keys) == before  # nothing went to the server's own account
    other.override["Risk"] = lambda m: (401, {"error": {"message": f"Incorrect API key provided: {SECRET}", "code": 401}})
    d = submit(person, flow)
    errors = " ".join(e["error"] for e in d["executions"])
    assert "[key]" in errors and SECRET not in str(d)
    assert len(stub.keys) == before  # and it never fell back to it


def test_own_key_opens_the_demo_and_does_not_use_its_daily_number(person, flow, stub, monkeypatch):
    from app.config import get_settings
    cfg = get_settings()
    monkeypatch.setattr(cfg, "demo_mode", True)
    monkeypatch.setattr(cfg, "demo_max_runs_per_day", 0)
    r = submit(person, flow)
    assert r.status_code == 429 and "Settings" in r.json()["detail"] and not person.get("/api/system/status").json()["runs_open"]
    add(person)
    assert person.get("/api/system/status").json()["runs_open"]
    assert submit(person, flow)["assessment"]["status"] == "complete"
