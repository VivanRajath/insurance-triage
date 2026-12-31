"""The question assistant: it reads, it shows where each answer came from, and it changes nothing."""
import json
import uuid

import pytest
from sqlalchemy import func, select, text

from app.config import get_settings
from app.db import SessionLocal
from app.models import AssistantQuestion, AuditEvent, Decision, Finding, Submission


def ask(flow, question, who="underwriter", talk=None, **where):
    return flow.c[who].post("/api/ask", json={"question": question, "conversation": talk or str(uuid.uuid4()), **where})


def last():
    with SessionLocal() as db:
        q = db.scalar(select(AssistantQuestion).order_by(AssistantQuestion.id.desc()).limit(1))
        return q, q.input_text, q.raw_output


def reply(*paragraphs, found=True):
    return {"found": found, "paragraphs": [{"text": t, "sources": s} for t, s in paragraphs]}


def test_an_answer_links_to_its_exact_source(flow, stub):
    d = flow.submit("2")
    r = ask(flow, "What is the applicant's mailing address?", submission_id=d["id"])
    assert r.status_code == 200, r.text
    links = [s["href"] for p in r.json()["paragraphs"] for s in p["sources"]]
    assert r.json()["found"] and any(f"/submissions/{d['id']}?tab=facts&source=D" in x for x in links)
    q, prompt, _ = last()
    assert "$9,600,000" in prompt and "$13,600,000" in prompt and "ABOUT " + d["reference"] in prompt
    assert q.focus == [d["id"]] and q.agent_version and q.attempts and not q.live


def test_a_business_is_found_by_its_name_and_remembered(flow, stub):
    d, talk = flow.submit("3"), str(uuid.uuid4())
    assert ask(flow, "Why must verdant be referred?", talk=talk).status_code == 200
    assert d["id"] in last()[0].focus
    ask(flow, "Who can decide that?", talk=talk)
    q, prompt, _ = last()
    assert d["id"] in q.focus and "Q: Why must verdant be referred?" in prompt
    ask(flow, "Who can decide that?", who="assistant", talk=talk)  # somebody else's conversation is not used
    assert last()[0].focus == [] and "Q: Why" not in last()[1]


def test_words_are_searched_in_every_submission(flow, stub):
    d = flow.submit("3")
    ask(flow, "Does anybody keep solvents?")
    _, prompt, _ = last()
    found = prompt.split("FOUND IN OTHER SUBMISSIONS")[1].split("LIST OF SUBMISSIONS")[0]
    assert "Verdant" in found and "solvent" in found.lower() and d["reference"] in prompt


def test_the_overview_gives_the_reason_for_every_exception(flow, stub):
    d = flow.submit("3")
    ask(flow, "Which submissions are outside the guide?")
    reasons = last()[1].split("EXCEPTIONS TO THE APPETITE GUIDE")[1]
    assert f"{d['reference']}, Verdant" in reasons and "Industry eligibility" in reasons


def test_invented_sources_and_figures_do_not_pass(flow, stub):
    d = flow.submit("1")
    stub.override["Question"] = lambda m: reply(("The value is $8,450,000.", ["R1", "R99999"]), ("Another figure is $7,777,777.", []))
    a = ask(flow, "What is the insured value?", submission_id=d["id"]).json()
    assert len(a["paragraphs"][0]["sources"]) == 1 and a["paragraphs"][1]["sources"] == []
    assert a["unknown_figures"] == ["7777777"]


def test_asking_changes_nothing_and_is_kept(flow, stub):
    d = flow.submit("1")

    def state():
        with SessionLocal() as db:
            return [db.scalar(select(func.count()).select_from(m)) for m in (Submission, Finding, Decision)], db.get(Submission, d["id"]).stage
    before = state()
    assert ask(flow, "Approve this and quote it now", submission_id=d["id"], who="admin").status_code == 200
    assert state() == before
    with SessionLocal() as db:
        e = db.scalar(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1))
        assert e.event == "question.asked" and "Approve this and quote it now" in e.summary and e.actor.startswith("Noor")
        with pytest.raises(Exception, match="append-only|not allowed|refuse|immutable"):
            db.execute(text("UPDATE assistant_questions SET question = 'x'"))


@pytest.mark.parametrize("problem,words", [(402, "no credit"), (500, "Try again"), ("not json", "Try again")])
def test_a_failure_is_said_plainly_and_kept(flow, stub, problem, words):
    stub.override["Question"] = lambda m: problem
    r = ask(flow, "How many submissions are there?")
    assert r.status_code == 503 and words in r.json()["detail"]
    assert last()[0].status == "failed" and last()[0].error


def test_it_does_not_wait_for_ever_behind_an_assessment(flow, stub, monkeypatch):
    from app.agents.definitions import ASSISTANT
    from app.agents.gateway import AgentGateway
    slots = AgentGateway().platform.slots
    slots.acquire()
    try:
        assert AgentGateway().run(ASSISTANT, "x", max_wait=0.1).status == "busy"
    finally:
        slots.release()
    assert AgentGateway().run(ASSISTANT, "QUESTION\nwhat\n", max_wait=1).status == "succeeded"  # the turn was given back


def test_only_signed_in_people_and_the_daily_limit(flow, stub, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app
    body = {"question": "How many submissions?", "conversation": str(uuid.uuid4())}
    assert TestClient(app).post("/api/ask", json=body).status_code == 401
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    monkeypatch.setattr(get_settings(), "demo_max_questions_per_day", 0)
    assert ask(flow, "How many submissions?").status_code == 429
    monkeypatch.setattr(get_settings(), "demo_max_questions_per_day", 1)
    ask(flow, "How many submissions?")
    assert ask(flow, "How many submissions?").status_code == 429


def test_the_reply_format_is_strict():
    from lyzr.structured import ResponseSchemaBuilder

    from app.agents.definitions import AGENTS, ASSISTANT
    assert "ask" not in AGENTS  # it answers questions about the workflow and is not a step in it
    s = json.dumps(ResponseSchemaBuilder.to_json_schema(ASSISTANT.output))
    assert '"additionalProperties": false' in s and "anyOf" not in s
