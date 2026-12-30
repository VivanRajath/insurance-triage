import os
import re

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql+psycopg://tarnfield@127.0.0.1:5433/tarnfield_test")
if not re.search(r"_test\b", TEST_DB.rsplit("/", 1)[-1]):  # tests wipe the schema
    raise SystemExit("TEST_DATABASE_URL must name a database ending in _test")
os.environ.update(DATABASE_URL=TEST_DB, JWT_SECRET="t" * 40, DEMO_PASSWORD="test-password-1", LYZR_API_KEY="stub-key",
                  LYZR_AGENT_API_URL="http://127.0.0.1:1", LYZR_MAX_ATTEMPTS="2")
# Whatever .env says, tests never use a real key or a real service.
os.environ.update(AGENT_PLATFORM="lyzr", LYZR_TIMEOUT_SECONDS="60", OPENAI_API_KEY="", GOOGLE_API_KEY="", ANTHROPIC_API_KEY="",
                  OPENAI_BASE_URL="http://127.0.0.1:1", GOOGLE_BASE_URL="http://127.0.0.1:1", CLAUDE_BASE_URL="http://127.0.0.1:1")

from pathlib import Path  # noqa: E402

import pytest  # noqa: E402

SAMPLES = Path(__file__).parents[2] / "samples"


@pytest.fixture(scope="session")
def database():
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.db import SessionLocal, engine
    from scripts.seed import seed_core
    with engine.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    with SessionLocal() as db:
        seed_core(db, "test-password-1")
    return engine


@pytest.fixture(scope="session")
def stub(database):
    from app.config import get_settings
    from tests.stub_lyzr import Stub
    s = Stub().start()
    get_settings().lyzr_agent_api_url = s.url
    return s


@pytest.fixture(autouse=True)
def _reset_stub(request):
    yield
    if "stub" in request.fixturenames:
        request.getfixturevalue("stub").override.clear()


@pytest.fixture(scope="session")
def clients(stub):
    """One signed-in browser per role."""
    from fastapi.testclient import TestClient

    from app.main import app
    out = {}
    for key, email in {"assistant": "imani", "underwriter": "theo", "senior": "renata", "cuo": "callum", "admin": "noor"}.items():
        c = TestClient(app)
        assert c.post("/api/auth/login", json={"email": f"{email}@tarnfield.example", "password": "test-password-1"}).status_code == 200
        out[key] = c
    return out


class Flow:
    def __init__(self, clients):
        self.c = clients

    def wait(self, sid):
        import time
        for _ in range(300):
            d = self.c["underwriter"].get(f"/api/submissions/{sid}").json()
            if d["runs"] and d["runs"][-1]["status"] != "running":
                return d
            time.sleep(0.1)
        raise AssertionError("assessment did not finish")

    def submit(self, scenario, only=None):
        folder = next(SAMPLES.glob(f"{scenario}-*"))
        files = [("files", (f.name, f.read_bytes())) for f in sorted(folder.iterdir()) if not only or only in f.name]
        r = self.c["assistant"].post("/api/submissions", data={"broker": "Test Broker"}, files=files)
        assert r.status_code == 201, r.text
        return self.wait(r.json()["id"])

    def verify(self, d, who="assistant"):
        lines = [{"label": f"Location {b['location_no']}", "amount": b["calculated"]} for b in d["tiv"]["breakdown"]]
        return self.c[who].post(f"/api/submissions/{d['id']}/tiv-verification", json={"lines": lines, "reason": "Checked against the schedule"})

    def decide(self, d, who, outcome):
        return self.c[who].post(f"/api/submissions/{d['id']}/decisions", json={
            "outcome": outcome, "reason": "Reviewed all of the findings", "assessment_id": d["assessment"]["id"]})

    def get(self, d, who="underwriter"):
        return self.c[who].get(f"/api/submissions/{d['id']}").json()


@pytest.fixture(scope="session")
def flow(clients):
    return Flow(clients)
