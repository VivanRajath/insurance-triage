"""The same journey on each agent platform. Real SDKs, stand-in servers: no keys and no credits."""
import pytest

from tests.stub_platforms import PlatformStub

PACKAGE = {"openai": "agents", "google": "google.adk", "claude": "anthropic"}
KEY = {"openai": "openai_api_key", "google": "google_api_key", "claude": "anthropic_api_key"}
ERROR = {  # what each service really sends when the account has no credit left
    "openai": (429, {"error": {"message": "You exceeded your current quota", "type": "insufficient_quota", "code": "insufficient_quota"}}),
    "google": (403, {"error": {"code": 403, "message": "Billing is not enabled", "status": "PERMISSION_DENIED"}}),
    "claude": (400, {"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}})}


@pytest.fixture(params=list(PACKAGE))
def other(request, monkeypatch):
    pytest.importorskip(PACKAGE[request.param], reason="needs requirements-platforms.txt")
    from app.config import get_settings
    s, cfg = PlatformStub(), get_settings()
    s.name = request.param
    monkeypatch.setattr(cfg, "agent_platform", s.name)
    monkeypatch.setattr(cfg, KEY[s.name], "stub-key")
    monkeypatch.setattr(cfg, f"{s.name}_base_url", s.url + ("/v1" if s.name == "openai" else ""))
    monkeypatch.setattr("time.sleep", lambda _: None) if request.node.name.startswith("test_retry") else None
    yield s
    s.server.shutdown()


def test_same_answer_on_every_platform(flow, stub, other):
    before = len(stub.calls)
    d = flow.submit("2")
    assert d["assessment"]["status"] == "complete", d["assessment"]["error"]
    assert (float(d["tiv"]["application_tiv"]), float(d["tiv"]["schedule_calculated_tiv"])) == (9_600_000, 13_600_000)
    assert {(e["platform"], e["live"], e["status"], e["lyzr_agent_id"]) for e in d["executions"]} == {(other.name, False, "succeeded", "")}
    assert len(d["executions"]) == len(other.requests) == 9 and len(stub.calls) == before  # nothing went to Lyzr
    status = flow.c["underwriter"].get("/api/system/status").json()
    assert status["agents_configured"] and not status["agents_live"] and status["platform"] != "Lyzr"


def test_exception_is_found_and_referred_on_every_platform(flow, other):
    d = flow.submit("3")
    assert d["mandatory_referral"] and flow.decide(d, "underwriter", "quote").status_code == 403


def ask(other):
    from app.agents.definitions import AGENTS
    from app.agents.gateway import AgentGateway
    return AgentGateway().run(AGENTS["risk"], "EXTRACTED FACTS:\n{}")


def test_retry_only_when_it_can_help(other):
    answers = iter([(503, {"error": {"message": "busy", "code": 503}}), "cut off {", {"claims_summary": "ok", "risk_factors": []}])
    from app.config import get_settings
    assert get_settings().lyzr_max_attempts == 2
    other.override["Risk"] = lambda m: next(answers)
    first = ask(other)
    assert first.status == "failed" and [a["ok"] for a in first.attempts] == [False, False] and first.raw_output == "cut off {"
    assert ask(other).status == "succeeded"
    other.override["Risk"], other.requests[:] = lambda m: ERROR[other.name], []
    r = ask(other)
    assert r.status == "failed" and len(r.attempts) == len(other.requests) == 1, r.attempts  # no credit: asking again is pointless


def test_strict_schema_and_no_key(other, monkeypatch):
    r = ask(other)
    assert r.status == "succeeded", r.error
    sent = str(other.requests[-1][2])
    assert "claims_summary" in sent and "risk_factors" in sent and "stub-key" not in sent
    if other.name == "openai":
        assert other.requests[-1][2]["store"] is False and other.requests[-1][2]["text"]["format"]["strict"] is True
        assert all(path.endswith("/responses") for path, _, _ in other.requests)  # no traces are uploaded
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), KEY[other.name], "")
    r = ask(other)
    assert r.status == "not_configured" and KEY[other.name].upper() in r.error


def test_claude_refusal_is_a_failure(monkeypatch, other):
    if other.name != "claude":
        pytest.skip("Claude only")
    other.override["stop"] = "refusal"
    r = ask(other)
    assert r.status == "failed" and "refusal" in r.error and len(r.attempts) == 1


def test_unknown_platform_is_refused():
    from pydantic import ValidationError

    from app.config import Settings
    with pytest.raises(ValidationError):
        Settings(agent_platform="other")


def test_missing_package_says_what_to_do(database, monkeypatch):
    import sys

    from app.config import get_settings
    cfg = get_settings()
    monkeypatch.setattr(cfg, "agent_platform", "claude")
    monkeypatch.setattr(cfg, "anthropic_api_key", "stub-key")
    monkeypatch.setitem(sys.modules, "anthropic", None)
    r = ask(None)
    assert r.status == "failed" and "requirements-platforms.txt" in r.error and len(r.attempts) == 1


def test_lyzr_calls_take_turns(flow, stub):
    import threading
    import time

    from tests.stub_lyzr import ANSWERS
    now, most, lock = [0], [0], threading.Lock()

    def slow(key):
        def answer(m):
            with lock:
                now[0] += 1
                most[0] = max(most[0], now[0])
            time.sleep(0.05)
            with lock:
                now[0] -= 1
            return ANSWERS[key](m)
        return answer
    stub.override.update({k: slow(k) for k in ANSWERS})
    assert flow.submit("1")["assessment"]["status"] == "complete"
    assert most[0] == 1
