"""Documents, dashboard, appetite guide, audit log and system status."""
from collections import Counter
from datetime import timedelta, timezone
from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, own_key
from ..agents.gateway import AgentGateway
from ..config import get_settings
from ..db import get_db
from ..documents.parse import render_page
from ..models import (AppetiteRule, Assessment, AuditEvent, Decision, Document, Finding, GuideVersion, Submission, User, now)
from ..rules.appetite import OPS, check_settings
from ..rules.authority import RANK_NAMES, SENIOR_LIMIT, UNDERWRITER_LIMIT
from ..rules.guide_data import CONSTRUCTION, INDUSTRIES
from ..security import require
from .submissions import row

router = APIRouter(prefix="/api", tags=["platform"])
read = require("submission.read")
edit = require("guide.edit")


# ---------- documents ----------
def get_doc(db: Session, did: int) -> Document:
    d = db.get(Document, did)
    if not d:
        raise HTTPException(404, "Document not found")
    return d


@router.get("/documents/{did}/file")
def original(did: int, db: Session = Depends(get_db), _: User = Depends(read)):
    d = get_doc(db, did)
    pdf = d.kind == "pdf"
    return Response(d.content, media_type="application/pdf" if pdf else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    headers={"Content-Disposition": f"{'inline' if pdf else 'attachment'}; filename*=UTF-8''{quote(d.filename)}",
                             "X-Content-Type-Options": "nosniff"})


@router.get("/documents/{did}/pages/{page}.png")
def page_image(did: int, page: int, db: Session = Depends(get_db), _: User = Depends(read)):
    d = get_doc(db, did)
    if d.kind != "pdf" or not 1 <= page <= d.page_count:
        raise HTTPException(404, "Page not found")
    return Response(render_page(d.content, page), media_type="image/png", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/documents/{did}/sheets")
def sheets(did: int, db: Session = Depends(get_db), _: User = Depends(read)):
    d = get_doc(db, did)
    return d.parsed.get("grid", [])


# ---------- dashboard ----------
@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), _: User = Depends(read)):
    subs = db.scalars(select(Submission)).all()
    since = now() - timedelta(days=7)
    first_done = dict(db.execute(select(Assessment.submission_id, func.min(Assessment.finished_at)).where(
        Assessment.status.in_(["complete", "partial"])).group_by(Assessment.submission_id)).all())
    final = dict(db.execute(select(Decision.submission_id, func.min(Decision.created_at)).where(
        Decision.outcome != "refer").group_by(Decision.submission_id)).all())
    prep = [(first_done[s.id] - s.received_at).total_seconds() for s in subs if s.id in first_done]
    decide = [(final[s.id] - s.received_at).total_seconds() for s in subs if s.id in final]
    current = [s.current_assessment_id for s in subs if s.current_assessment_id]
    colours = db.execute(select(Finding.colour, func.count()).where(Finding.assessment_id.in_(current)).group_by(Finding.colour)).all()
    missing = set(db.scalars(select(Finding.assessment_id).where(
        Finding.assessment_id.in_(current), Finding.category == "documentation", Finding.colour == "YELLOW")))
    exceptions = db.execute(select(Finding.rule_code, func.count(func.distinct(Finding.assessment_id))).where(
        Finding.assessment_id.in_(current), Finding.is_exception).group_by(Finding.rule_code).order_by(func.count().desc()).limit(6)).all()
    titles = dict(db.execute(select(AppetiteRule.code, AppetiteRule.title).order_by(AppetiteRule.guide_version_id)).all())
    is_open = [s for s in subs if s.stage != "decided"]
    days = [(now() - timedelta(days=i)).date() for i in range(13, -1, -1)]
    received = Counter(s.received_at.astimezone(timezone.utc).date() for s in subs)
    return {
        "total": len(subs), "new": sum(s.received_at >= since for s in subs),
        "pending_review": sum(s.stage in ("ready_for_review", "awaiting_information", "tiv_verification", "referred") for s in subs),
        "mandatory_referrals": sum(s.mandatory_referral for s in is_open),
        "missing_information": sum(s.current_assessment_id in missing for s in is_open),
        "tiv_pending": sum(s.tiv_status == "verification_required" for s in is_open),
        "decided": sum(s.stage == "decided" for s in subs),
        "avg_preparation_seconds": sum(prep) / len(prep) if prep else None,
        "avg_decision_seconds": sum(decide) / len(decide) if decide else None,
        "by_stage": Counter(s.stage for s in subs), "by_priority": Counter(s.priority for s in is_open),
        "colours": dict(colours), "top_exceptions": [{"rule": f"{titles.get(r, '')} ({r})", "count": n} for r, n in exceptions],
        "volume": [{"day": d.isoformat(), "count": received.get(d, 0)} for d in days]}


# ---------- appetite guide ----------
def guide_json(g: GuideVersion, rules: bool = True) -> dict:
    return {**row(g), "rules": [row(r) for r in g.rules] if rules else None, "rule_count": len(g.rules)}


def get_draft(db: Session, gid: int) -> GuideVersion:
    g = db.scalar(select(GuideVersion).where(GuideVersion.id == gid).with_for_update())
    if not g:
        raise HTTPException(404, "Guide version not found")
    if g.status != "draft":
        raise HTTPException(409, "Published versions cannot change. Create a draft instead.")
    return g


@router.get("/guides")
def guides(db: Session = Depends(get_db), _: User = Depends(read)):
    return {"versions": [guide_json(g, False) for g in db.scalars(select(GuideVersion).order_by(GuideVersion.version.desc()))],
            "authority": [{"role": RANK_NAMES[1], "limit": f"Up to and including ${UNDERWRITER_LIMIT:,}"},
                          {"role": RANK_NAMES[2], "limit": f"Above ${UNDERWRITER_LIMIT:,}, up to and including ${SENIOR_LIMIT:,}"},
                          {"role": RANK_NAMES[3], "limit": f"Above ${SENIOR_LIMIT:,}"}],
            "industries": INDUSTRIES, "construction": CONSTRUCTION}


@router.get("/guides/{gid}")
def guide(gid: int, db: Session = Depends(get_db), _: User = Depends(read)):
    g = db.get(GuideVersion, gid)
    if not g:
        raise HTTPException(404, "Guide version not found")
    return guide_json(g)


@router.post("/guides/draft", status_code=201)
def new_draft(db: Session = Depends(get_db), user: User = Depends(edit)):
    if db.scalar(select(GuideVersion.id).where(GuideVersion.status == "draft")):
        raise HTTPException(409, "A draft already exists")
    base = db.scalar(select(GuideVersion).where(GuideVersion.status == "published"))
    top = db.scalar(select(func.max(GuideVersion.version)))
    g = GuideVersion(version=top + 1, status="draft", settings=base.settings, notes="")
    g.rules = [AppetiteRule(**{c.key: getattr(r, c.key) for c in AppetiteRule.__table__.columns if c.key not in ("id", "guide_version_id")})
               for r in base.rules]
    db.add(g)
    audit.record(db, "guide.draft_created", f"Draft guide v{g.version} created from v{base.version}", user=user)
    db.commit()
    return {"id": g.id}


class RuleEdit(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    text: str = Field(min_length=5, max_length=4000)
    outcome: str = Field(pattern="^(eligible|refer|outside|info)$")
    value: object
    active: bool


def check_value(op: str, value) -> bool:
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    if op in ("in", "not_in"):
        return isinstance(value, list) and bool(value) and all(isinstance(v, str) for v in value)
    if op == "between":
        return isinstance(value, list) and len(value) == 2 and all(map(number, value))
    if op == "eq":
        return isinstance(value, bool)
    return op in OPS and number(value)


@router.put("/guides/{gid}/rules/{rid}")
def edit_rule(gid: int, rid: int, body: RuleEdit, db: Session = Depends(get_db), user: User = Depends(edit)):
    g = get_draft(db, gid)
    r = next((r for r in g.rules if r.id == rid), None)
    if not r:
        raise HTTPException(404, "Rule not found")
    if not check_value(r.op, body.value):
        raise HTTPException(400, "The value does not fit this rule")
    before = {k: getattr(r, k) for k in body.model_fields_set}
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    audit.record(db, "guide.rule_edited", f"Draft v{g.version}: rule {r.code} edited", user=user, data={"before": before, "after": body.model_dump()})
    db.commit()
    return row(r)


class SettingsEdit(BaseModel):
    settings: dict
    notes: str = Field("", max_length=2000)


@router.put("/guides/{gid}/settings")
def edit_settings(gid: int, body: SettingsEdit, db: Session = Depends(get_db), user: User = Depends(edit)):
    g = get_draft(db, gid)
    try:
        problem = check_settings(body.settings)
    except (TypeError, ValueError):
        problem = "The settings are not valid"
    if problem:
        raise HTTPException(400, problem)
    audit.record(db, "guide.settings_edited", f"Draft v{g.version}: settings edited", user=user, data={"before": g.settings, "after": body.settings})
    g.settings, g.notes = body.settings, body.notes
    db.commit()
    return {"ok": True}


@router.post("/guides/{gid}/publish")
def publish(gid: int, db: Session = Depends(get_db), user: User = Depends(edit)):
    g = get_draft(db, gid)
    old = db.scalar(select(GuideVersion).where(GuideVersion.status == "published"))
    if old:
        old.status = "retired"
        db.flush()
    g.status, g.published_at, g.published_by_id = "published", now(), user.id
    audit.record(db, "guide.published", f"Guide v{g.version} published; earlier assessments keep their own version", user=user)
    db.commit()
    return {"ok": True}


# ---------- audit and status ----------
@router.get("/audit")
def audit_log(limit: int = 200, db: Session = Depends(get_db), _: User = Depends(read)):
    return [row(e) for e in db.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(min(limit, 1000)))]


@router.get("/audit/verify")
def audit_verify(db: Session = Depends(get_db), _: User = Depends(read)):
    return audit.verify_chain(db)


@router.get("/system/status")
def status(_: User = Depends(read), own: own_key.OwnKey | None = Depends(own_key.current)):
    agents, cfg = AgentGateway(own=own), get_settings()
    p, missing = agents.platform, agents.missing_key
    return {"agents_configured": not missing, "agents_live": not missing and p.live, "model": p.model, "platform": p.label,
            "key_name": missing or p.key_name, "own_key": bool(own),
            "runs_open": bool(own) or not cfg.demo_mode or cfg.demo_max_runs_per_day > 0}
