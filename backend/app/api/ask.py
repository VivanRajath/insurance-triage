import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from .. import ask, audit, own_key
from ..agents.definitions import ASSISTANT
from ..agents.gateway import AgentGateway
from ..config import get_settings
from ..db import get_db
from ..models import AssistantQuestion, Submission, User
from ..security import require

router = APIRouter(prefix="/api", tags=["ask"])


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=500)
    conversation: uuid.UUID
    submission_id: int | None = None  # the page the person is on
    client_id: int | None = None


def check_limit(db: Session) -> None:
    """Every question costs agent credits, so visitors of the public demonstration share a number a day (UTC)."""
    cfg = get_settings()
    if not cfg.demo_mode:
        return
    if cfg.demo_max_questions_per_day <= 0:
        raise HTTPException(429, "Questions are switched off in this demo, unless you add your own agent key in Settings.")
    db.execute(text("SELECT pg_advisory_xact_lock(7303)"))
    today = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    if db.scalar(select(func.count()).select_from(AssistantQuestion).where(AssistantQuestion.created_at >= today, ~AssistantQuestion.own_key)) >= cfg.demo_max_questions_per_day:
        raise HTTPException(429, f"This demo answers {cfg.demo_max_questions_per_day} questions a day, and today's are used.")


@router.post("/ask")
def answer(body: Question, db: Session = Depends(get_db), user: User = Depends(require("submission.read")),
           own: own_key.OwnKey | None = Depends(own_key.current)):
    if not own:
        check_limit(db)
    question, conversation = " ".join(body.question.split()), str(body.conversation)
    earlier = db.scalars(select(AssistantQuestion).where(AssistantQuestion.conversation == conversation, AssistantQuestion.user_id == user.id)
                         .order_by(AssistantQuestion.id.desc()).limit(3)).all()[::-1]
    page = []
    if body.submission_id and db.get(Submission, body.submission_id):
        page = [body.submission_id]
    elif body.client_id:
        page = list(db.scalars(select(Submission.id).where(Submission.client_id == body.client_id).order_by(Submission.id.desc()).limit(ask.MAX_FOCUS)))
    records, focus = ask.gather(db, user, question, page, earlier)
    prompt = ask.message(question, user, records, earlier)
    db.commit()  # gives the connection back while the agent works
    res = AgentGateway(own=own).run(ASSISTANT, prompt, "question", max_wait=20)
    checked = ask.check(res.output, records, question) if res.output else None
    row = AssistantQuestion(user_id=user.id, conversation=conversation, question=question, focus=focus, status=res.status, answer=checked,
                            platform=res.platform, live=res.live, lyzr_agent_id=res.lyzr_agent_id, session_id=res.session_id, model=res.model,
                            agent_version=ASSISTANT.version, own_key=bool(own), attempts=res.attempts, input_text=prompt, raw_output=res.raw_output, error=res.error,
                            duration_ms=res.duration_ms)
    db.add(row)
    db.flush()
    audit.record(db, "question.asked", f"Asked the assistant: {question}", user=user,
                 data={"question_id": row.id, "status": res.status, "platform": res.platform, "agent_version": ASSISTANT.version})
    db.commit()
    if not checked:
        raise HTTPException(503, {
            "busy": "The agents are reading a submission just now. Ask again in a minute.",
            "not_configured": "The assistant has no agent key yet. Add your own in Settings, or ask an administrator to add one on the server.",
        }.get(res.status, "The agent service has no credit left, so the assistant cannot answer." if "402" in res.error
              else "The assistant could not answer just now. Try again."))
    return {"id": row.id, "live": res.live, **checked}
