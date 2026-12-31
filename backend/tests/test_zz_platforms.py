"""The same journey on each agent platform. Real SDKs, stand-in servers: no keys and no credits."""
import pytest

from tests.stub_platforms import PlatformStub

PACKAGE = {"openai": "agents", "google": "google.adk", "claude": "anthropic"}
MODEL = {"openai": "openai:gpt-6.2-sol", "google": "google:gemini-3.5-flash-lite", "claude": "claude:claude-opus-5-6"}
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
    monkeypatch.setattr(cfg, "agent_model", MODEL[s.name])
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


@pytest.mark.parametrize("model", ["other:some-model", "gpt-5.2", "google:", "lyzr:openai/gpt-0"])
def test_a_wrong_model_name_is_refused_at_start(database, model):
    from app.agents.gateway import AgentGateway
    with pytest.raises(ValueError, match="model"):
        AgentGateway(model)


def test_the_old_platform_setting_is_refused_not_ignored():
    from pydantic import ValidationError

    from app.config import Settings
    with pytest.raises(ValidationError, match="AGENT_MODEL"):
        Settings(agent_platform="google")


def with_models(monkeypatch, tmp_path, team, **agents):
    """The real GitAgent files, with other models in agent.yaml."""
    import shutil

    import yaml

    from app.agents import definitions
    root = tmp_path / "gitagent"
    shutil.copytree(definitions.ROOT, root)
    for path, model in [(root, team), *((root / "agents" / k, m) for k, m in agents.items())]:
        data = yaml.safe_load((path / "agent.yaml").read_text(encoding="utf-8")) | {"model": model}
        (path / "agent.yaml").write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    for k, d in definitions.load(root)[0].items():
        monkeypatch.setitem(definitions.AGENTS, k, d)


def test_one_line_in_the_gitagent_file_switches_all_or_one(flow, stub, other, monkeypatch, tmp_path):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "agent_model", "")
    with_models(monkeypatch, tmp_path, {"preferred": "lyzr:openai/gpt-5.2"}, risk={"preferred": MODEL[other.name]})
    d = flow.submit("1")
    assert d["assessment"]["status"] == "complete", d["assessment"]["error"]
    assert {e["agent_key"] for e in d["executions"] if e["platform"] == other.name} == {"risk"} and len(other.requests) == 1
    with_models(monkeypatch, tmp_path / "all", {"preferred": MODEL[other.name]})
    assert {e["platform"] for e in flow.submit("1")["executions"]} == {other.name}


def test_fallback_answers_when_the_preferred_model_has_no_credit(flow, stub, other, monkeypatch, tmp_path):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "agent_model", "")
    with_models(monkeypatch, tmp_path, {"preferred": "lyzr:openai/gpt-5.2", "fallback": [MODEL[other.name]]})
    stub.override["Risk"] = lambda m: 402
    d = flow.submit("1")
    assert d["assessment"]["status"] == "complete", d["assessment"]["error"]
    run = next(e for e in d["executions"] if e["agent_key"] == "risk")
    assert run["platform"] == other.name and [(a["attempt"], a["model"], a["ok"]) for a in run["attempts"]] == [
        (1, "lyzr:openai/gpt-5.2", False), (2, MODEL[other.name], True)]
    assert len(other.requests) == 1  # the other five agents stayed on Lyzr
    other.override["Risk"] = lambda m: ERROR[other.name]
    r = ask(other)
    assert r.status == "failed" and "402" in r.error and MODEL[other.name] in r.error  # both reasons are kept


def test_no_fallback_unless_someone_adds_one():
    from app.agents.definitions import AGENTS
    assert {a.models for a in AGENTS.values()} == {("lyzr:openai/gpt-5.2",)}


def test_lyzr_can_serve_other_providers_models(flow, stub, monkeypatch):
    from app.config import get_settings
    for model, sent in {"anthropic/claude-sonnet-4-5": ("Anthropic", "claude-sonnet-4-5", "lyzr_anthropic"),
                        "google/gemini-2.5-flash": ("Google", "gemini-2.5-flash", "lyzr_google")}.items():
        monkeypatch.setattr(get_settings(), "agent_model", f"lyzr:{model}")
        r = ask(None)
        assert r.status == "succeeded", r.error
        body = stub.agents[r.lyzr_agent_id]  # what the SDK really sent when it registered the agent
        assert (body["provider_id"], body["model"].split("/")[-1], body["llm_credential_id"]) == sent
    before = len(stub.agents)
    monkeypatch.setattr(get_settings(), "agent_model", "lyzr:groq/llama-3.3-70b-versatile")
    r = ask(None)
    assert r.status == "failed" and "LYZR_LLM_CREDENTIAL_ID" in r.error and len(stub.agents) == before


def test_missing_package_says_what_to_do(database, monkeypatch):
    import sys

    from app.config import get_settings
    cfg = get_settings()
    monkeypatch.setattr(cfg, "agent_model", MODEL["claude"])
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
