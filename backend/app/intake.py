"""Receiving files and starting assessments."""
import hashlib
import re

from fastapi import HTTPException, UploadFile
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import audit, clients
from .agents import pipeline
from .agents.gateway import AgentGateway
from .config import get_settings
from .demo import check_daily_limit
from .documents.parse import UnsupportedFile, parse, sniff_kind
from .models import Assessment, Broker, Client, Document, GuideVersion, SourceReference, Submission, User, now


def read_upload(f: UploadFile) -> tuple[str, bytes]:
    limit = get_settings().max_upload_mb * 1024 * 1024
    content = f.file.read(limit + 1)
    if len(content) > limit:
        raise HTTPException(413, f"{f.filename} is larger than {get_settings().max_upload_mb} MB")
    name = re.sub(r"[^\w .()&-]", "_", (f.filename or "document").replace("\\", "/").split("/")[-1])[-200:]
    return name, content


def create_submission(db: Session, broker_name: str, business_name: str, user: User | None, client: Client | None = None) -> Submission:
    broker = db.scalar(select(Broker).where(func.lower(Broker.name) == broker_name.lower()))
    if not broker:
        broker = Broker(name=broker_name)
        db.add(broker)
        db.flush()
    sub = Submission(reference="pending", broker_id=broker.id, business_name=client.name if client else business_name or pipeline.PENDING_NAME)
    db.add(sub)
    db.flush()
    sub.reference = f"TRN-{now().year}-{sub.id:05d}"
    audit.record(db, "submission.received", f"Submission {sub.reference} received from {broker.name}",
                 submission_id=sub.id, user=user, data={"broker": broker.name})
    if client:
        clients.assign(db, sub, client, "Chosen when the submission was added.", user)
    elif business_name:
        clients.attach(db, sub, business_name, user=user)
    return sub


def read_files(files: list[tuple[str, bytes]]) -> list[tuple[str, bytes, str, dict]]:
    """Reads the text of each file. Call it before the first database write: a scan can take a minute on a small
    server, and the first write locks the audit log, so everybody else would wait."""
    out = []
    for name, content in files:
        try:
            kind = sniff_kind(content)
        except UnsupportedFile as exc:
            raise HTTPException(415, f"{name}: {exc}")
        out.append((name, content, kind, parse(kind, content)))
    return out


def add_documents(db: Session, sub: Submission, files: list[tuple[str, bytes, str, dict]], user: User | None) -> dict:
    """Takes the result of read_files."""
    added, duplicates = [], []
    existing = {d.sha256: d.filename for d in db.scalars(select(Document).where(Document.submission_id == sub.id))}
    count = len(existing)
    for name, content, kind, parsed in files:
        sha = hashlib.sha256(content).hexdigest()
        if sha in existing:
            duplicates.append(name)
            audit.record(db, "document.duplicate", f"{name} is identical to {existing[sha]} and was not added",
                         submission_id=sub.id, user=user, data={"sha256": sha})
            continue
        count += 1
        label = f"D{count}"
        doc = Document(submission_id=sub.id, label=label, filename=name, kind=kind, sha256=sha, size=len(content),
                       page_count=parsed["pages"], parse_status=parsed["status"], parse_notes=parsed["notes"],
                       content=content, parsed=parsed, uploaded_by_id=user.id if user else None)
        db.add(doc)
        db.flush()
        db.add_all([SourceReference(document_id=doc.id, ref=f"{label}:{s['ref']}", page=s.get("page"), sheet=s.get("sheet"),
                                    cell=s.get("cell"), bbox=s.get("bbox"), text=s["text"]) for s in parsed["segments"]])
        existing[sha] = name
        added.append(name)
        audit.record(db, "document.received", f"{name} received and read ({parsed['status']})", submission_id=sub.id, user=user,
                     data={"label": label, "sha256": sha, "size": len(content), "notes": parsed["notes"]})
    return {"added": added, "duplicates": duplicates}


def begin_assessment(db: Session, sub: Submission, trigger: str, saved_replies=None, own=None) -> int:
    """own: the person's own agent key, if they added one. Caller must hold a row lock on the submission. Commits, then queues the run."""
    if db.scalar(select(Assessment.id).where(Assessment.submission_id == sub.id, Assessment.status == "running")):
        raise HTTPException(409, "An assessment is already running")
    if sub.stage == "decided":
        raise HTTPException(409, "A final decision is recorded, so this submission is closed")
    docs = db.scalars(select(Document).where(Document.submission_id == sub.id).order_by(Document.id)).all()
    if not docs:
        raise HTTPException(400, "Add at least one document first")
    guide = db.scalar(select(GuideVersion).where(GuideVersion.status == "published"))
    if not guide:
        raise HTTPException(409, "No appetite guide is published")
    if not saved_replies and not own:  # those cost the owner of this server nothing
        check_daily_limit(db)
    last = db.scalar(select(func.max(Assessment.version)).where(Assessment.submission_id == sub.id)) or 0
    a = Assessment(submission_id=sub.id, version=last + 1, guide_version_id=guide.id, trigger=trigger, own_key=bool(own),
                   documents_used=[{"label": d.label, "filename": d.filename, "sha256": d.sha256} for d in docs])
    db.add(a)
    sub.stage = "processing"
    db.commit()
    pipeline.start(a.id, saved_replies or (AgentGateway(own=own) if own else None))
    return a.id
