from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import audit, own_key, worklist
from ..db import get_db
from ..intake import add_documents, begin_assessment, create_submission, read_files, read_upload
from ..models import (AgentExecution, Assessment, AuditEvent, Claim, Client, ClarificationRequest, ClarificationRevision,
                      Decision, Document, ExtractedField, Finding, HumanReview, Location, Recommendation, SourceReference,
                      Submission, User)
from ..own_key import OwnKey
from ..rules.authority import RANK_NAMES
from ..security import require
from ..workflow import authority_for, needs_reassessment, options_for, refresh_stage, tiv_state

router = APIRouter(prefix="/api", tags=["submissions"])
Reason = Field(min_length=10, max_length=4000)


def row(obj, *skip) -> dict:
    out = {}
    for c in obj.__table__.columns:
        if c.key not in skip:
            v = getattr(obj, c.key)
            out[c.key] = str(v) if isinstance(v, Decimal) else v.isoformat() if isinstance(v, datetime) else v
    return out


def locked(db: Session, sid: int) -> Submission:
    sub = db.scalar(select(Submission).where(Submission.id == sid).with_for_update(of=Submission))
    if not sub:
        raise HTTPException(404, "Submission not found")
    return sub


def open_sub(db: Session, sid: int) -> Submission:
    sub = locked(db, sid)
    if sub.stage == "decided":
        raise HTTPException(409, "A final decision is recorded, so this submission is closed")
    if sub.stage == "processing":
        raise HTTPException(409, "Wait for the current assessment to finish")
    return sub


def brief(s: Submission) -> dict:
    return {"id": s.id, "reference": s.reference, "business_name": s.business_name, "broker": s.broker.name,
            "client_id": s.client_id, "client_reference": s.client.reference if s.client else None, "client_name": s.client.name if s.client else None,
            "received_at": s.received_at.isoformat(), "stage": s.stage, "priority": s.priority,
            "appetite_status": s.appetite_status, "tiv_status": s.tiv_status, "mandatory_referral": s.mandatory_referral,
            "assigned_to": s.assigned_to.name if s.assigned_to else None, "assigned_to_id": s.assigned_to_id}


@router.get("/submissions")
def list_submissions(db: Session = Depends(get_db), _: User = Depends(require("submission.read"))):
    subs = db.scalars(select(Submission).order_by(Submission.id.desc()).limit(2000)).all()
    colours: dict[int, dict] = {}
    current = {s.current_assessment_id: s.id for s in subs if s.current_assessment_id}
    for aid, colour in db.execute(select(Finding.assessment_id, Finding.colour).where(Finding.assessment_id.in_(current))):
        c = colours.setdefault(current[aid], {})
        c[colour] = c.get(colour, 0) + 1
    return [{**brief(s), "colours": colours.get(s.id, {})} for s in subs]


@router.get("/my-work")
def my_work(db: Session = Depends(get_db), user: User = Depends(require("submission.read"))):
    return worklist.for_user(db, user)


@router.post("/submissions", status_code=201)
def create(files: list[UploadFile] = File(...), broker: str = Form(..., min_length=2, max_length=200),
           business_name: str = Form("", max_length=200), client_id: int | None = Form(None), db: Session = Depends(get_db),
           user: User = Depends(require("submission.create")), own: OwnKey | None = Depends(own_key.current)):
    client = db.get(Client, client_id) if client_id else None
    if client_id and not client:
        raise HTTPException(400, "Choose a client from the list")
    uploads = read_files([read_upload(f) for f in files])
    sub = create_submission(db, broker.strip(), business_name.strip(), user, client)
    result = add_documents(db, sub, uploads, user)
    begin_assessment(db, sub, f"Submission created by {user.name}", own=own)
    return {"id": sub.id, "reference": sub.reference, **result}


@router.post("/submissions/{sid}/documents")
def upload_more(sid: int, files: list[UploadFile] = File(...), db: Session = Depends(get_db),
                user: User = Depends(require("submission.create")), own: OwnKey | None = Depends(own_key.current)):
    uploads = read_files([read_upload(f) for f in files])
    sub = open_sub(db, sid)
    result = add_documents(db, sub, uploads, user)
    if result["added"]:
        begin_assessment(db, sub, f"Documents added by {user.name}", own=own)
    db.commit()
    return result


@router.post("/submissions/{sid}/assess")
def assess(sid: int, db: Session = Depends(get_db), user: User = Depends(require("submission.process")),
           own: OwnKey | None = Depends(own_key.current)):
    sub = locked(db, sid)
    audit.record(db, "assessment.requested", "New assessment requested", submission_id=sid, user=user)
    return {"assessment_id": begin_assessment(db, sub, f"Requested by {user.name}", own=own)}


class Assign(BaseModel):
    user_id: int | None


@router.get("/underwriters")
def underwriters(db: Session = Depends(get_db), _: User = Depends(require("submission.read"))):
    return [{"id": u.id, "name": u.name, "role_name": u.role.name} for u in db.scalars(select(User).where(User.active))
            if u.role.authority_rank > 0]


@router.post("/submissions/{sid}/assign")
def assign(sid: int, body: Assign, db: Session = Depends(get_db), user: User = Depends(require("submission.assign"))):
    sub = locked(db, sid)
    target = db.get(User, body.user_id) if body.user_id else None
    if body.user_id and not (target and target.active and target.role.authority_rank > 0):
        raise HTTPException(400, "Choose an underwriter")
    sub.assigned_to_id = target.id if target else None
    audit.record(db, "submission.assigned", f"Assigned to {target.name if target else 'nobody'}", submission_id=sid, user=user)
    db.commit()
    return {"ok": True}


@router.get("/submissions/{sid}")
def detail(sid: int, assessment_id: int | None = None, db: Session = Depends(get_db),
           user: User = Depends(require("submission.read"))):
    sub = db.get(Submission, sid)
    if not sub:
        raise HTTPException(404, "Submission not found")
    runs = db.scalars(select(Assessment).where(Assessment.submission_id == sid).order_by(Assessment.version)).all()
    db.refresh(sub)  # a run may have finished since the first read; its result must be shown with it
    aid = assessment_id or sub.current_assessment_id
    a = next((r for r in runs if r.id == aid), None)
    if assessment_id and not a:
        raise HTTPException(404, "Assessment not found")
    docs = {d.id: d for d in sub.documents}

    def of(model, *skip):
        return [row(x, *skip) for x in db.scalars(select(model).where(model.assessment_id == a.id).order_by(model.id))] if a else []

    authority = authority_for(db, sid, aid)
    tiv = authority["tiv"]
    reviews = db.scalars(select(HumanReview).where(HumanReview.submission_id == sid).order_by(HumanReview.id)).all()
    findings = of(Finding)
    overrides = {r.target_id: r for r in reviews if r.kind == "finding_override"}
    for f in findings:
        o = overrides.get(f["id"])
        f["override"] = {"colour": o.data["new_colour"], "reason": o.reason, "by": o.user.name, "at": o.created_at.isoformat()} if o else None
    fields = []
    if a:
        for f in db.scalars(select(ExtractedField).where(ExtractedField.assessment_id == a.id).order_by(ExtractedField.id)):
            fields.append({**row(f), "ref": f.source.ref if f.source else None, "document": docs[f.document_id].filename})
    rec = db.scalar(select(Recommendation).where(Recommendation.assessment_id == a.id)) if a else None
    # Everything any finding, field or calculation cites, resolved once so the viewer can jump to it.
    cited = {r for f in findings for r in f["evidence"]} | {f["ref"] for f in fields if f["ref"]}
    if tiv["calc"]:
        cited |= {r for b in tiv["calc"].breakdown for r in b["refs"].values() if r}
        cited |= {r for d in tiv["calc"].discrepancies for r in d["refs"]}
    sources = {s.ref: {"document_id": s.document_id, "page": s.page, "sheet": s.sheet, "cell": s.cell, "bbox": s.bbox, "text": s.text}
               for s in db.scalars(select(SourceReference).where(SourceReference.document_id.in_(docs), SourceReference.ref.in_(cited)))}
    clar = db.scalars(select(ClarificationRequest).where(ClarificationRequest.submission_id == sid).order_by(ClarificationRequest.id.desc()))
    names = {u.id: u.name for u in db.scalars(select(User))}
    return {
        **brief(sub), "broker_email": sub.broker.email, "assessment": {**row(a), "guide_version": a.guide_version.version} if a else None,
        "is_current": aid == sub.current_assessment_id,
        "needs_reassessment": bool(a and aid == sub.current_assessment_id and needs_reassessment(db, sub, a)),
        "runs": [{"id": r.id, "version": r.version, "status": r.status, "step": r.step, "error": r.error, "trigger": r.trigger,
                  "started_at": r.started_at.isoformat(), "guide_version": r.guide_version.version} for r in runs],
        "documents": [row(d, "content", "parsed") for d in sub.documents],
        "fields": fields, "locations": of(Location), "claims": of(Claim), "findings": findings, "sources": sources,
        "tiv": {**(row(tiv["calc"]) if tiv["calc"] else {}), "state": tiv["status"], "verified": tiv["verified"],
                "verified_amount": str(tiv["amount"]) if tiv["amount"] is not None else None,
                "required_role": RANK_NAMES.get(authority["rank"]), "authority_reason": authority["reason"],
                "review": {"by": tiv["review"].user.name, "reason": tiv["review"].reason, "at": tiv["review"].created_at.isoformat(),
                           "lines": tiv["review"].data["lines"]} if tiv["review"] else None},
        "recommendation": row(rec) if rec else None,
        "executions": of(AgentExecution, "input_text", "raw_output"),
        "clarifications": [{**row(c), "revisions": [{**row(v), "author": names.get(v.author_id, "Summary agent")} for v in c.revisions]} for c in clar],
        "reviews": [{**row(r), "by": r.user.name} for r in reviews],
        "decisions": [{**row(d), "by": d.user.name, "referred_to": RANK_NAMES.get(d.referred_to_rank)} for d in
                      db.scalars(select(Decision).where(Decision.submission_id == sid).order_by(Decision.id))],
        "decision_options": options_for(db, sub, user)}


@router.get("/submissions/{sid}/audit")
def audit_trail(sid: int, db: Session = Depends(get_db), _: User = Depends(require("submission.read"))):
    return [row(e) for e in db.scalars(select(AuditEvent).where(AuditEvent.submission_id == sid).order_by(AuditEvent.id))]


@router.get("/executions/{eid}")
def execution(eid: int, db: Session = Depends(get_db), _: User = Depends(require("submission.read"))):
    e = db.get(AgentExecution, eid)
    if not e:
        raise HTTPException(404, "Execution not found")
    return row(e)


# ---------- human review ----------
def current_assessment(db: Session, sub: Submission) -> Assessment:
    a = db.get(Assessment, sub.current_assessment_id) if sub.current_assessment_id else None
    if not a:
        raise HTTPException(409, "There is no assessment to review yet")
    return a


class Override(BaseModel):
    colour: str = Field(pattern="^(RED|YELLOW|GREEN|GREY)$")
    reason: str = Reason


@router.post("/findings/{fid}/override")
def override(fid: int, body: Override, db: Session = Depends(get_db), user: User = Depends(require("finding.override"))):
    f = db.get(Finding, fid)
    if not f:
        raise HTTPException(404, "Finding not found")
    sub = open_sub(db, db.get(Assessment, f.assessment_id).submission_id)
    if f.assessment_id != sub.current_assessment_id:
        raise HTTPException(409, "This finding belongs to an earlier assessment")
    if f.unread:
        raise HTTPException(409, "This value could not be read. Correct it, then run a new assessment.")
    if f.is_exception:
        raise HTTPException(409, "An appetite exception cannot be overridden. It must be referred.")
    db.add(HumanReview(submission_id=sub.id, assessment_id=f.assessment_id, user_id=user.id, kind="finding_override", target_id=fid,
                       data={"old_colour": f.colour, "new_colour": body.colour, "criterion": f.criterion}, reason=body.reason))
    audit.record(db, "finding.overridden", f"{f.criterion}: {f.colour} changed to {body.colour}", submission_id=sub.id, user=user,
                 data={"finding_id": fid, "from": f.colour, "to": body.colour, "reason": body.reason})
    db.commit()
    return {"ok": True}


class Correction(BaseModel):
    value: str = Field(min_length=1, max_length=2000)
    reason: str = Reason


@router.post("/fields/{fid}/correct")
def correct(fid: int, body: Correction, db: Session = Depends(get_db), user: User = Depends(require("field.correct"))):
    f = db.get(ExtractedField, fid)
    if not f:
        raise HTTPException(404, "Field not found")
    sub = open_sub(db, db.get(Assessment, f.assessment_id).submission_id)
    if f.assessment_id != sub.current_assessment_id:
        raise HTTPException(409, "This value belongs to an earlier assessment")
    label = db.get(Document, f.document_id).label
    db.add(HumanReview(submission_id=sub.id, assessment_id=f.assessment_id, user_id=user.id, kind="field_correction", target_id=fid,
                       data={"key": [label, f.entity, f.entity_no, f.name], "old_value": f.value, "new_value": body.value.strip(),
                             "source_ref": f.source.ref if f.source else ""}, reason=body.reason))
    audit.record(db, "field.corrected", f'{f.name.replace("_", " ")} changed from "{f.value}" to "{body.value}"',
                 submission_id=sub.id, user=user, data={"field_id": fid, "reason": body.reason})
    db.commit()
    return {"ok": True}


class TivLine(BaseModel):
    label: str = Field(max_length=200)
    amount: Decimal = Field(ge=0, le=Decimal("1e13"), decimal_places=2)
    included: bool = True
    note: str = Field("", max_length=500)


class TivVerification(BaseModel):
    lines: list[TivLine] = Field(min_length=1, max_length=2000)
    reason: str = Reason


@router.post("/submissions/{sid}/tiv-verification")
def verify_tiv(sid: int, body: TivVerification, db: Session = Depends(get_db), user: User = Depends(require("tiv.verify"))):
    sub = open_sub(db, sid)
    current_assessment(db, sub)
    calc = tiv_state(db, sub.current_assessment_id)["calc"]
    if not calc:
        raise HTTPException(409, "There is no TIV calculation to verify")
    if len(body.lines) < len(calc.breakdown):
        raise HTTPException(400, "Every scheduled location needs a line. Untick a location to leave it out.")
    if any(not ln.included and not ln.note.strip() for ln in body.lines):
        raise HTTPException(400, "Say why each location is left out")
    total = sum((ln.amount for ln in body.lines if ln.included), Decimal(0)).quantize(Decimal("0.01"))  # the server adds up, never the browser
    if total <= 0:
        raise HTTPException(400, "The verified TIV must be more than zero")
    db.add(HumanReview(submission_id=sid, assessment_id=calc.assessment_id, user_id=user.id, kind="tiv_verification", target_id=calc.id,
                       data={"fingerprint": calc.fingerprint, "verified_tiv": str(total), "authority_rank": user.role.authority_rank,
                             "lines": [ln.model_dump(mode="json") for ln in body.lines]}, reason=body.reason))
    refresh_stage(db, sub)
    authority = authority_for(db, sid, sub.current_assessment_id)
    role = RANK_NAMES[authority["rank"]]
    audit.record(db, "tiv.verified", " ".join([f"TIV verified at ${total:,.2f}; {role} authority applies.", authority["reason"]]).strip(), submission_id=sid, user=user,
                 data={"calculation_id": calc.id, "application_tiv": calc.application_tiv, "schedule_tiv": calc.schedule_calculated_tiv,
                       "verified_tiv": total, "required_role": role, "reason": body.reason})
    db.commit()
    return {"verified_tiv": str(total), "required_role": role}


# ---------- broker clarification ----------
class Draft(BaseModel):
    subject: str = Field(min_length=3, max_length=300)
    body: str = Field(min_length=10, max_length=20000)


class ClarReason(BaseModel):
    reason: str = Reason


def get_request(db: Session, cid: int, *statuses: str) -> tuple[ClarificationRequest, Submission]:
    req = db.get(ClarificationRequest, cid)
    if not req:
        raise HTTPException(404, "Request not found")
    sub = open_sub(db, req.submission_id)
    db.refresh(req)
    if req.status not in statuses:
        raise HTTPException(409, f"This request is {req.status.replace('_', ' ')}")
    return req, sub


@router.post("/submissions/{sid}/clarifications", status_code=201)
def write_clarification(sid: int, body: Draft, db: Session = Depends(get_db), user: User = Depends(require("clarification.edit"))):
    sub = open_sub(db, sid)
    a = current_assessment(db, sub)
    req = ClarificationRequest(submission_id=sid, assessment_id=a.id)
    req.revisions = [ClarificationRevision(revision=1, subject=body.subject, body=body.body, author_id=user.id)]
    db.add(req)
    refresh_stage(db, sub)
    audit.record(db, "clarification.drafted", "Broker clarification written by hand", submission_id=sid, user=user, data={"request_id": req.id})
    db.commit()
    return {"id": req.id}


@router.post("/clarifications/{cid}/revise")
def revise(cid: int, body: Draft, db: Session = Depends(get_db), user: User = Depends(require("clarification.edit"))):
    req, sub = get_request(db, cid, "pending_approval", "approved")
    n = req.revisions[-1].revision + 1
    db.add(ClarificationRevision(request_id=cid, revision=n, subject=body.subject, body=body.body, author_id=user.id))
    req.status, req.approved_revision = "pending_approval", None  # any edit needs a new approval
    audit.record(db, "clarification.edited", f"Broker clarification edited (revision {n})", submission_id=sub.id, user=user, data={"request_id": cid})
    db.commit()
    return {"revision": n}


class Approve(BaseModel):
    revision: int


@router.post("/clarifications/{cid}/approve")
def approve(cid: int, body: Approve, db: Session = Depends(get_db), user: User = Depends(require("clarification.approve"))):
    req, sub = get_request(db, cid, "pending_approval")
    if body.revision != req.revisions[-1].revision:
        raise HTTPException(409, "The text changed since you opened it. Read the latest version first.")
    req.status, req.approved_revision = "approved", body.revision
    audit.record(db, "clarification.approved", f"Broker clarification revision {body.revision} approved", submission_id=sub.id, user=user, data={"request_id": cid})
    db.commit()
    return {"ok": True}


@router.post("/clarifications/{cid}/reject")
def reject(cid: int, body: ClarReason, db: Session = Depends(get_db), user: User = Depends(require("clarification.approve"))):
    req, sub = get_request(db, cid, "pending_approval", "approved")
    req.status = "rejected"
    refresh_stage(db, sub)
    audit.record(db, "clarification.rejected", "Broker clarification rejected", submission_id=sub.id, user=user, data={"request_id": cid, "reason": body.reason})
    db.commit()
    return {"ok": True}


@router.post("/clarifications/{cid}/sent")
def mark_sent(cid: int, db: Session = Depends(get_db), user: User = Depends(require("clarification.approve"))):
    """The platform sends no email. A person sends the approved text and records it here."""
    req, sub = get_request(db, cid, "approved")
    req.status = "sent"
    refresh_stage(db, sub)
    audit.record(db, "clarification.sent", f"{user.name} recorded that revision {req.approved_revision} was sent to {sub.broker.name}",
                 submission_id=sub.id, user=user, data={"request_id": cid})
    db.commit()
    return {"ok": True}


# ---------- decision ----------
class DecisionIn(BaseModel):
    outcome: str = Field(pattern="^(quote|decline|refer)$")
    reason: str = Reason
    assessment_id: int


@router.post("/submissions/{sid}/decisions", status_code=201)
def decide(sid: int, body: DecisionIn, db: Session = Depends(get_db), user: User = Depends(require("decision.make"))):
    sub = locked(db, sid)
    if body.assessment_id != sub.current_assessment_id:
        raise HTTPException(409, "A newer assessment exists. Review it before deciding.")
    opts = options_for(db, sub, user)
    choice = opts["options"][body.outcome]
    if not choice["allowed"]:
        raise HTTPException(403, choice["reason"])
    a = current_assessment(db, sub)
    tiv = tiv_state(db, a.id)
    rec = db.scalar(select(Recommendation).where(Recommendation.assessment_id == a.id))
    d = Decision(submission_id=sid, assessment_id=a.id, recommendation_id=rec.id if rec else None, guide_version_id=a.guide_version_id,
                 user_id=user.id, user_role=user.role.name, outcome=body.outcome, reason=body.reason, verified_tiv=tiv["amount"],
                 required_rank=opts["required_rank"], mandatory_referral=sub.mandatory_referral,
                 referred_to_rank=opts["referral_target"] if body.outcome == "refer" else None)
    db.add(d)
    refresh_stage(db, sub)
    label = {"quote": "Quote", "decline": "Decline", "refer": f"Refer to {RANK_NAMES[opts['referral_target']]}"}[body.outcome]
    audit.record(db, "decision.recorded", f"Decision: {label}", submission_id=sid, user=user,
                 data={"decision_id": d.id, "outcome": body.outcome, "reason": body.reason, "assessment_version": a.version,
                       "guide_version": a.guide_version.version, "verified_tiv": tiv["amount"],
                       "system_recommendation": rec.system_action if rec else None})
    db.commit()
    return {"id": d.id, "stage": sub.stage}
