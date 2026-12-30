import hashlib
import json

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from .models import AuditEvent, Document, User, now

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
    prev, count, logged = GENESIS, 0, {}
    for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id)):
        if e.prev_hash != prev or e.hash != _digest(prev, e):
            return {"valid": False, "checked": count, "broken_at": e.id}
        prev, count = e.hash, count + 1
        if e.event == "document.received":
            logged[e.submission_id, e.data["label"]] = e.data["sha256"]
    # The log is intact. Now check that each stored file is still the one that arrived.
    files = 0
    for did in db.scalars(select(Document.id).order_by(Document.id)).all():
        sid, label, name, content = db.execute(select(
            Document.submission_id, Document.label, Document.filename, Document.content).where(Document.id == did)).one()
        if logged.pop((sid, label), None) != hashlib.sha256(content).hexdigest():
            return {"valid": False, "checked": count, "broken_at": None, "problem": f"{name} (document {did}) is not the file that was received."}
        files += 1
    if logged:
        return {"valid": False, "checked": count, "broken_at": None, "problem": f"{len(logged)} received file(s) are missing."}
    return {"valid": True, "checked": count, "broken_at": None, "files": files}
