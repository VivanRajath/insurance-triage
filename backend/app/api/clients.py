from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import audit, clients
from ..db import get_db
from ..models import AuditEvent, Broker, Client, Decision, Document, Submission, User
from ..security import require
from ..workflow import tiv_state
from .submissions import Reason, brief, locked, row

router = APIRouter(prefix="/api", tags=["clients"])
read, write = require("submission.read"), require("submission.create")


def as_json(c: Client) -> dict:
    return {**row(c, "name_key"), "reference": c.reference}


@router.get("/clients")
def list_clients(db: Session = Depends(get_db), _: User = Depends(read)):
    stats: dict[int, dict] = {}
    for cid, stage, received, broker in db.execute(select(Submission.client_id, Submission.stage, Submission.received_at, Broker.name)
                                                   .join(Broker, Broker.id == Submission.broker_id).where(Submission.client_id.is_not(None))):
        s = stats.setdefault(cid, {"submissions": 0, "open": 0, "last": received, "brokers": set()})
        s["submissions"] += 1
        s["open"] += stage != "decided"
        s["last"] = max(s["last"], received)
        s["brokers"].add(broker)
    return {"clients": [{**as_json(c), "submissions": s["submissions"], "open": s["open"], "last_received": s["last"] and s["last"].isoformat(),
                         "brokers": sorted(s["brokers"])}
                        for c in db.scalars(select(Client).order_by(func.lower(Client.name), Client.id))
                        for s in [stats.get(c.id, {"submissions": 0, "open": 0, "last": None, "brokers": []})]],
            "unfiled": [brief(s) for s in db.scalars(select(Submission).where(
                Submission.client_id.is_(None), Submission.stage != "processing").order_by(Submission.id.desc()))]}


@router.get("/intake-options")
def intake_options(db: Session = Depends(get_db), _: User = Depends(read)):
    return {"brokers": db.scalars(select(Broker.name).order_by(Broker.name)).all(),
            "clients": [{"id": c.id, "reference": c.reference, "name": c.name} for c in db.scalars(select(Client).order_by(Client.name))]}


class ClientIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    fein: str = Field("", max_length=20)
    email: str = Field("", max_length=200, pattern=r"^$|^[^@\s]+@[^@\s]+\.[^@\s]+$")


def checked(db: Session, body: ClientIn, own_id: int | None = None) -> tuple[str, str]:
    name, fein = body.name.strip(), clients.tax_number(body.fein)
    if not clients.name_key(name):
        raise HTTPException(400, "Enter the business name")
    if body.fein.strip() and not fein:
        raise HTTPException(400, "A FEIN has 9 digits, for example 12-3456789")
    clients.lock(db)
    for c in db.scalars(select(Client).where(Client.id != (own_id or 0), or_(
            Client.name_key == clients.name_key(name), (Client.fein == fein) & (Client.fein != "")))):
        if fein and c.fein == fein:
            raise HTTPException(409, f"This FEIN belongs to {c.reference}, {c.name}")
        if not (fein and c.fein):  # same name: only two different tax numbers prove two businesses
            raise HTTPException(409, f"{c.reference} is already called {c.name}. If this is another business, both need a FEIN.")
    return name, fein


@router.post("/clients", status_code=201)
def create_client(body: ClientIn, db: Session = Depends(get_db), user: User = Depends(write)):
    name, fein = checked(db, body)
    c = clients.create(db, name, fein, body.email.strip(), user)
    db.commit()
    return as_json(c)


def get_client(db: Session, cid: int) -> Client:
    c = db.get(Client, cid)
    if not c:
        raise HTTPException(404, "Client not found")
    return c


@router.put("/clients/{cid}")
def edit_client(cid: int, body: ClientIn, db: Session = Depends(get_db), user: User = Depends(write)):
    c = get_client(db, cid)
    name, fein = checked(db, body, cid)
    db.refresh(c)
    before = {"name": c.name, "fein": c.fein, "email": c.email}
    c.name, c.name_key, c.fein, c.email = name, clients.name_key(name), fein, body.email.strip()
    audit.record(db, "client.changed", f"Client {c.reference} details changed", user=user,
                 data={"client_id": c.id, "before": before, "after": {"name": c.name, "fein": c.fein, "email": c.email}})
    db.commit()
    return as_json(c)


@router.get("/clients/{cid}")
def client_detail(cid: int, db: Session = Depends(get_db), _: User = Depends(read)):
    c = get_client(db, cid)
    subs = db.scalars(select(Submission).where(Submission.client_id == cid).order_by(Submission.id.desc())).all()
    ids = [s.id for s in subs]
    outcome = {d.submission_id: {"outcome": d.outcome, "by": d.user.name, "at": d.created_at.isoformat()} for d in db.scalars(
        select(Decision).where(Decision.submission_id.in_(ids)).order_by(Decision.id))}

    def value(s):
        calc = tiv_state(db, s.current_assessment_id)
        amount = calc["amount"] or (calc["calc"] and calc["calc"].schedule_calculated_tiv)
        return str(amount) if amount is not None else None
    names = {s.id: s.reference for s in subs}
    return {**as_json(c), "submissions": [{**brief(s), "value": value(s), "decision": outcome.get(s.id)} for s in subs],
            "documents": [{"id": d.id, "filename": d.filename, "submission_id": d.submission_id, "reference": names[d.submission_id],
                           "uploaded_at": d.uploaded_at.isoformat()} for d in db.scalars(
                select(Document).where(Document.submission_id.in_(ids)).order_by(Document.id.desc()))],
            # What people did, and what happened to the record itself. Every agent step is in each submission's own history.
            "activity": [row(e) for e in db.scalars(select(AuditEvent).where(or_(
                AuditEvent.data["client_id"].as_integer() == cid,
                AuditEvent.submission_id.in_(ids) & AuditEvent.event.in_(["submission.received", "assessment.completed", "assessment.stopped"]),
                AuditEvent.submission_id.in_(ids) & AuditEvent.actor_id.is_not(None))).order_by(AuditEvent.id.desc()).limit(50))]}


class Move(BaseModel):
    client_id: int
    reason: str = Reason


@router.post("/submissions/{sid}/client")
def move(sid: int, body: Move, db: Session = Depends(get_db), user: User = Depends(write)):
    sub, c = locked(db, sid), get_client(db, body.client_id)
    if sub.client_id == c.id:
        raise HTTPException(409, "It is already filed under this client")
    clients.assign(db, sub, c, f"Chosen by a person: {body.reason}", user)
    db.commit()
    return {"ok": True}
