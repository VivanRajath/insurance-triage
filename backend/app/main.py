import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import select, text

from . import audit, demo
from .agents.gateway import AgentGateway
from .api import ask, auth, clients, platform, settings, submissions
from .config import get_settings
from .db import SessionLocal
from .models import Assessment, Submission, now
from .workflow import refresh_stage

logging.basicConfig(level=logging.INFO)


def close_interrupted_runs() -> None:
    """A restart kills running assessments. Say so, instead of leaving them running for ever."""
    with SessionLocal() as db:
        for a in db.scalars(select(Assessment).where(Assessment.status == "running")):
            a.status, a.error, a.finished_at = "failed", "The server restarted during this assessment. Run it again.", now()
            sub = db.get(Submission, a.submission_id)
            sub.current_assessment_id = sub.current_assessment_id or a.id
            refresh_stage(db, sub)
            audit.record(db, "assessment.failed", f"Assessment v{a.version} was interrupted by a restart", submission_id=sub.id)
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    AgentGateway()  # a mistake in AGENT_MODEL stops the server here, not in the middle of an assessment
    close_interrupted_runs()
    if get_settings().demo_mode:  # in the background, so the server answers its health check at once
        threading.Thread(target=demo.load_samples, daemon=True).start()
    yield


app = FastAPI(title="Tarnfield Underwriting Intelligence Platform", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(submissions.router)
app.include_router(clients.router)
app.include_router(ask.router)
app.include_router(platform.router)
app.include_router(settings.router)


@app.get("/api/health")
def health():
    with SessionLocal() as db:
        db.execute(text("SELECT 1"))
    return {"ok": True}
