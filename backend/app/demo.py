"""The public demonstration: one-click users, the daily limit on new assessments, and the sample submissions."""
import hashlib
import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Assessment, Document, Submission

log = logging.getLogger(__name__)
SAMPLES = Path(__file__).parents[2] / "samples"
RECORDED = SAMPLES / "recorded"
SAMPLE_TRIGGER = "Sample data, from saved agent replies"

USERS = [("assistant", "Imani Brooks"), ("underwriter", "Theo Marsh"), ("senior_underwriter", "Renata Vance"),
         ("cuo", "Callum Strand"), ("admin", "Noor Haddad")]

BROKERS = {"Harbor Ridge Insurance Brokers": "submissions@harborridge.example", "Northgate Commercial Brokers": "newbusiness@northgate.example",
           "Summit Lane Insurance Agency": "team@summitlane.example"}
SAMPLE_BROKER = {"1": 0, "2": 1, "3": 0, "4": 2, "5": 1}


def email_of(name: str) -> str:
    return f"{name.split()[0].lower()}@tarnfield.example"


EMAILS = {email_of(name) for _, name in USERS}


def check_daily_limit(db: Session) -> None:
    """Every new assessment costs agent credits, so visitors share a small number a day (UTC)."""
    cfg = get_settings()
    if not cfg.demo_mode:
        return
    if cfg.demo_max_runs_per_day <= 0:
        raise HTTPException(429, "New assessments are switched off in this demo, unless you add your own agent key in Settings. "
                                 "The submissions already here can be reviewed and decided.")
    db.execute(text("SELECT pg_advisory_xact_lock(7302)"))  # two visitors at once cannot both take the last one
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if db.scalar(select(func.count()).select_from(Assessment).where(
            Assessment.started_at >= today, Assessment.trigger != SAMPLE_TRIGGER, ~Assessment.own_key)) >= cfg.demo_max_runs_per_day:
        raise HTTPException(429, f"This demo allows {cfg.demo_max_runs_per_day} new assessments a day, and today's are used. You can add your own agent key in Settings. "
                                 "The submissions already here can still be reviewed and decided. The count restarts at midnight UTC.")


def file_hashes(folder: Path) -> list[str]:
    return [hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(folder.iterdir())]


def load_samples() -> None:
    """Adds samples 1 to 5 once, using agent replies saved from live runs. No agent is called.

    Safe on every restart: a sample whose files are already here is left alone, unless a restart cut its processing short."""
    from .agents.recorded import SavedReplies
    from .db import SessionLocal, engine
    from .intake import add_documents, begin_assessment, create_submission, read_files
    try:
        with engine.begin() as lock, SessionLocal() as db:
            lock.execute(text("SELECT pg_advisory_xact_lock(7301)"))  # two servers starting together take turns
            for folder in sorted(p for p in SAMPLES.iterdir() if p.is_dir() and re.match("[1-5]-", p.name)):
                sub = db.scalar(select(Submission).join(Document, Document.submission_id == Submission.id).where(
                    Document.sha256 == file_hashes(folder)[0]).order_by(Submission.id).limit(1))
                if sub:
                    last = db.scalar(select(Assessment).where(Assessment.submission_id == sub.id).order_by(Assessment.id.desc()).limit(1))
                    if last and not (last.trigger == SAMPLE_TRIGGER and last.status == "failed"):
                        continue
                else:
                    files = read_files([(f.name, f.read_bytes()) for f in sorted(folder.iterdir())])
                    sub = create_submission(db, list(BROKERS)[SAMPLE_BROKER[folder.name[0]]], "", None)
                    add_documents(db, sub, files, None)
                begin_assessment(db, sub, SAMPLE_TRIGGER, SavedReplies(RECORDED / f"{folder.name}.json"))
                log.info("Loading sample %s as %s", folder.name, sub.reference)
    except Exception:
        log.exception("The sample submissions could not be loaded")  # the application itself still works
