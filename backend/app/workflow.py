"""Shared workflow state: TIV verification, decision options and the stage a submission is in."""
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (Assessment, ClarificationRequest, Decision, Finding, HumanReview, Submission, TivCalculation, User)
from .rules.authority import decision_options


def tiv_state(db: Session, assessment_id: int | None) -> dict:
    """The one place that says whether a TIV may be used for authority.

    A human verification stays valid for a later assessment only while the underlying figures are
    identical (same fingerprint)."""
    calc = assessment_id and db.scalar(select(TivCalculation).where(TivCalculation.assessment_id == assessment_id))
    if not calc:
        return {"calc": None, "verified": False, "amount": None, "review": None, "status": "not_calculated"}
    submission_id = db.get(Assessment, assessment_id).submission_id
    review = next((r for r in db.scalars(select(HumanReview).where(
        HumanReview.submission_id == submission_id, HumanReview.kind == "tiv_verification")
        .order_by(HumanReview.id.desc())) if r.data["fingerprint"] == calc.fingerprint), None)
    if review:
        return {"calc": calc, "verified": True, "amount": Decimal(review.data["verified_tiv"]), "review": review,
                "status": "human_verified"}
    ok = calc.status == "reconciled"
    return {"calc": calc, "verified": ok, "amount": calc.schedule_calculated_tiv if ok else None, "review": None,
            "status": calc.status}


def options_for(db: Session, sub: Submission, user: User) -> dict:
    a = db.get(Assessment, sub.current_assessment_id) if sub.current_assessment_id else None
    tiv = tiv_state(db, sub.current_assessment_id)
    prior = [(d.user_id, d.outcome, d.referred_to_rank) for d in db.scalars(
        select(Decision).where(Decision.submission_id == sub.id).order_by(Decision.id))]
    running = db.scalar(select(Assessment.id).where(Assessment.submission_id == sub.id, Assessment.status == "running"))
    stale = a and needs_reassessment(db, sub, a)
    return decision_options(rank=user.role.authority_rank, user_id=user.id, tiv=tiv["amount"],
                            tiv_verified=tiv["verified"], mandatory_referral=sub.mandatory_referral, prior=prior,
                            assessed=bool(a and a.status in ("complete", "partial") and not running and not stale))


def needs_reassessment(db: Session, sub: Submission, a: Assessment) -> bool:
    """True when documents or corrected values arrived after the assessment was made."""
    if {d.label for d in sub.documents} != {d["label"] for d in a.documents_used}:
        return True
    return bool(db.scalar(select(HumanReview.id).where(
        HumanReview.submission_id == sub.id, HumanReview.kind == "field_correction",
        HumanReview.created_at > a.started_at).limit(1)))


def refresh_stage(db: Session, sub: Submission) -> None:
    db.flush()
    a = db.get(Assessment, sub.current_assessment_id) if sub.current_assessment_id else None
    tiv = tiv_state(db, sub.current_assessment_id)
    sub.tiv_status = tiv["status"]
    last = db.scalar(select(Decision).where(Decision.submission_id == sub.id).order_by(Decision.id.desc()).limit(1))
    if last:
        sub.stage = "referred" if last.outcome == "refer" else "decided"
    elif not a or a.status == "failed":
        sub.stage = "processing_failed" if a else "received"
    elif not tiv["verified"]:
        sub.stage = "tiv_verification"
    else:
        waiting = db.scalar(select(ClarificationRequest.id).where(
            ClarificationRequest.submission_id == sub.id,
            ClarificationRequest.status.in_(["pending_approval", "approved", "sent"])).limit(1))
        yellow = db.scalar(select(Finding.id).where(Finding.assessment_id == a.id, Finding.colour == "YELLOW").limit(1))
        sub.stage = "awaiting_information" if waiting and yellow else "ready_for_review"
