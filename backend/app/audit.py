import hashlib
import json

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import AuditEvent, User, now

GENESIS = "0" * 64


def _digest(prev: str, e: AuditEvent) -> str:
    body = json.dumps([prev, e.submission_id, e.actor_id, e.actor, e.event, e.summary, e.data,
                       e.at.timestamp()], sort_keys=True, default=str)
    return hashlib.sha256(body.encode()).hexdigest()


def record(db: Session, event: str, summary: str, *, submission_id: int | None = None,
           user: User | None = None, actor: str = "system", data: dict | None = None) -> None:
    """Append an audit event inside the caller's transaction."""
    db.flush()
    db.execute(text("SELECT pg_advisory_xact_lock(740011)"))  # serialise the chain
    prev = db.scalar(select(AuditEvent.hash).order_by(AuditEvent.id.desc()).limit(1)) or GENESIS
    # Round-trip through JSON so the digest matches what Postgres will hand back.
    clean = json.loads(json.dumps(data or {}, default=str))
    e = AuditEvent(submission_id=submission_id, actor_id=user.id if user else None,
                   actor=f"{user.name} ({user.role.name})" if user else actor,
                   event=event, summary=summary, data=clean, at=now(), prev_hash=prev)
    e.hash = _digest(prev, e)
    db.add(e)
    db.flush()


def verify_chain(db: Session) -> dict:
    prev, count = GENESIS, 0
    for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id)):
        if e.prev_hash != prev or e.hash != _digest(prev, e):
            return {"valid": False, "checked": count, "broken_at": e.id}
        prev, count = e.hash, count + 1
    return {"valid": True, "checked": count, "broken_at": None}
