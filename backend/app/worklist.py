"""What each open submission needs next, in one plain sentence, and whether the signed-in person can do it.

It only points the way. Every rule is still enforced where the action happens."""
from sqlalchemy import case, select
from sqlalchemy.orm import Session

from .models import Assessment, ClarificationRequest, Decision, Submission, User
from .rules.authority import RANK_NAMES
from .security import permissions
from .workflow import options_for, tiv_state

LIMIT = 100  # the most urgent open submissions; the full list is on the Submissions page


def _value_gap(db: Session, sub: Submission) -> str:
    calc = tiv_state(db, sub.current_assessment_id)["calc"]
    if not calc:
        return "The insured value could not be worked out."
    form, rows = calc.application_tiv, calc.schedule_calculated_tiv
    if form and rows and abs(form - rows) > 1:
        return f"The application says ${form:,.0f} but the property schedule adds up to ${rows:,.0f}."
    return f"{calc.discrepancies[0]['title']}." if calc.discrepancies else "A person must check the insured value."


def next_step(db: Session, sub: Submission, user: User) -> dict:
    """yours: this person can do it now. section: where in the submission to do it."""
    can = permissions(user)

    def mine(action, why, section):
        return {"yours": True, "action": action, "why": why, "section": section}

    def waiting(on, why="", section="summary"):
        return {"yours": False, "action": f"Waiting for {on}", "why": why, "section": section}

    def either(permission, on, action, why, section):
        return mine(action, why, section) if permission in can else waiting(on, why, section)

    if sub.stage in ("received", "processing"):
        return waiting("the agents", "The documents are being read.")
    if sub.stage == "wrong_documents":
        return either("submission.create", "an assistant", "Add the right documents", db.get(Assessment, sub.current_assessment_id).error, "summary")
    if sub.stage == "processing_failed":
        return either("submission.process", "an assistant", "Run the assessment again", "It stopped before it finished.", "summary")

    options = options_for(db, sub, user)["options"] if "decision.make" in can else {}
    allowed = {k for k, o in options.items() if o["allowed"]}
    other = sub.assigned_to and sub.assigned_to_id != user.id

    def decide(action, why):
        return waiting(sub.assigned_to.name, why, "decision") if other else mine(action, why, "decision")

    if sub.stage == "referred":
        last = db.scalar(select(Decision).where(Decision.submission_id == sub.id).order_by(Decision.id.desc()).limit(1))
        why = f"{last.user.name} referred it: {last.reason}"
        if "quote" in allowed:
            return decide("Decide on this referral", why)
        if "refer" in allowed and sub.tiv_status not in ("reconciled", "human_verified"):
            return mine("Confirm the insured value", _value_gap(db, sub), "tiv")
        return waiting(f"a {RANK_NAMES[last.referred_to_rank]}", why, "decision")
    if sub.mandatory_referral and "refer" in allowed:  # needs nobody else first, whatever else is open
        return decide("Refer it", "It falls outside the appetite guide, so it must be referred.")
    request = db.scalar(select(ClarificationRequest).where(
        ClarificationRequest.submission_id == sub.id, ClarificationRequest.status.in_(["pending_approval", "approved", "sent"]))
        .order_by(ClarificationRequest.id.desc()).limit(1))
    if request and request.status == "pending_approval":
        return either("clarification.approve", "an assistant", "Check the question to the broker",
                      _value_gap(db, sub) if sub.stage == "tiv_verification" else "Some information is missing or does not match.", "clarification")
    if request and request.status == "approved":
        return either("clarification.approve", "an assistant", "Send the question to the broker", "It is approved but not recorded as sent.", "clarification")
    if sub.stage == "awaiting_information":
        return waiting("the broker", "The question has been sent.", "clarification")
    if sub.stage == "tiv_verification":
        return either("tiv.verify", "an assistant", "Confirm the insured value", _value_gap(db, sub), "tiv")
    if "quote" in allowed:
        return decide("Make a decision", "The checks are done.")
    if "refer" in allowed:
        return decide("Refer it", options["quote"]["reason"])
    if sub.mandatory_referral:
        return waiting("an underwriter to refer it", "It falls outside the appetite guide.", "decision")
    return waiting("an underwriter", "The checks are done.", "decision")


def for_user(db: Session, user: User) -> dict:
    urgency = case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=Submission.priority, else_=4)
    subs = db.scalars(select(Submission).where(Submission.stage != "decided")
                      .order_by(urgency, Submission.received_at, Submission.id).limit(LIMIT + 1)).all()
    rows = [{"id": s.id, "reference": s.reference, "business_name": s.business_name, "broker": s.broker.name, "priority": s.priority,
             "received_at": s.received_at.isoformat(), **next_step(db, s, user)} for s in subs[:LIMIT]]
    return {"yours": [r for r in rows if r["yours"]], "waiting": [r for r in rows if not r["yours"]], "more": len(subs) > LIMIT}
