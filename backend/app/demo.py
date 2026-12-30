"""The public demonstration: who may sign in with one click, and how many new assessments visitors may start."""
from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Assessment

USERS = [("assistant", "Imani Brooks"), ("underwriter", "Theo Marsh"), ("senior_underwriter", "Renata Vance"),
         ("cuo", "Callum Strand"), ("admin", "Noor Haddad")]


def email_of(name: str) -> str:
    return f"{name.split()[0].lower()}@tarnfield.example"


EMAILS = {email_of(name) for _, name in USERS}


def check_daily_limit(db: Session) -> None:
    """Every new assessment costs agent credits, so visitors share a small number a day (UTC)."""
    cfg = get_settings()
    if not cfg.demo_mode:
        return
    if cfg.demo_max_runs_per_day <= 0:
        raise HTTPException(429, "New assessments are switched off in this demo. The submissions already here can be reviewed and decided.")
    db.execute(text("SELECT pg_advisory_xact_lock(7302)"))  # two visitors at once cannot both take the last one
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if db.scalar(select(func.count()).select_from(Assessment).where(Assessment.started_at >= today)) >= cfg.demo_max_runs_per_day:
        raise HTTPException(429, f"This demo allows {cfg.demo_max_runs_per_day} new assessments a day, and today's are used. "
                                 "The submissions already here can still be reviewed and decided. The count restarts at midnight UTC.")
