"""One adapter per agent platform. The workflow, the rules and the audit trail do not know which one is in use.

An adapter does one thing: run one agent once and return its untouched reply. Retries, checking the reply and
recording the run are shared, in gateway.py. To add a platform, write a class with these members and list it in
PLATFORMS and in definitions.PLATFORM_NAMES. The other SDKs are optional (requirements-platforms.txt), so each is imported only when it is used.
"""
import asyncio
import hashlib
import json
import threading
from dataclasses import dataclass
from functools import lru_cache

from lyzr import Studio
from lyzr.exceptions import APIError, LyzrError, NotFoundError, RateLimitError, TimeoutError
from lyzr.providers import parse_model
from lyzr.structured import ResponseSchemaBuilder
from lyzr.urls import ServiceURLs
from sqlalchemy import delete, select

from ..config import LYZR_PROD_URL, Settings
from ..db import SessionLocal
from ..models import LyzrAgent
from .definitions import COMMON, AgentDef

_register_lock, _studio_lock = threading.Lock(), threading.Lock()


@dataclass
class Reply:
    text: str
    model: str = ""  # the model that really answered, when the platform says so


class CallFailed(Exception):
    def __init__(self, message: str, retry: bool = False, wait: bool = True):
        super().__init__(message)
        self.retry, self.wait = retry, wait


def failed(exc: Exception, status: int | None = None, retry: bool | None = None) -> CallFailed:
    """Rate limits, timeouts and server errors are worth another try. Bad keys, no credit and bad requests are not."""
    if retry is None:
        retry = status is None or status in (408, 429) or status >= 500
    code = f" ({status})" if status else ""
    return CallFailed(f"{type(exc).__name__}{code}: {exc}", retry)


def system_prompt(d: AgentDef) -> str:
    return f"You are the {d.name}.\nRole: {d.role}\nGoal: {d.goal}\n\n{d.instructions}{COMMON}"


class Lyzr:
    """lyzr-adk 0.1.13 as published. Agents are registered on Lyzr and appear in Lyzr Studio.

    SDK calls used: Studio(api_key, env, timeout), studio.create_agent(..., response_model=...),
    studio.get_agent(id), agent.run(message, session_id, user_id)."""
    label, key_name = "Lyzr", "LYZR_API_KEY"
    own = False  # True when a person's own key is used instead of the server's, see own_key.py

    # Lyzr's shared credential for each provider, as in GitAgent's Lyzr adapter. Others need LYZR_LLM_CREDENTIAL_ID.
    CREDENTIALS = {"OpenAI": "lyzr_openai", "Anthropic": "lyzr_anthropic", "Google": "lyzr_google", "Perplexity": "lyzr_perplexity"}

    def __init__(self, cfg: Settings, model: str):
        self.cfg, self.key, self.model, self.live, self.stale = cfg, cfg.lyzr_api_key, model, cfg.lyzr_is_live, False
        self.agent_id = ""
        self.slots = self._slots_for(cfg.lyzr_parallel_calls)

    @staticmethod
    @lru_cache
    def _slots_for(n: int) -> threading.Semaphore:
        """Shared by every assessment in this process, so two submissions at once also take turns."""
        return threading.Semaphore(max(1, n))

    @staticmethod
    @lru_cache(maxsize=4)
    def _studio_for(api_key: str, url: str, timeout: int) -> Studio:
        """One client per key: building a Studio takes about three seconds."""
        return Lyzr._new_studio(api_key, url, timeout)

    @staticmethod
    def _new_studio(api_key: str, url: str, timeout: int) -> Studio:
        env = "prod" if url == LYZR_PROD_URL else ServiceURLs(agent_api=url, rag_api=url, rai_api=url)
        return Studio(api_key=api_key, env=env, timeout=timeout)

    def key_status(self, key: str) -> int:
        """200 when Lyzr accepts the key. Looks up an agent that cannot exist, which costs nothing."""
        try:
            self._new_studio(key, self.cfg.lyzr_agent_api_url.rstrip("/"), 20).get_agent("0" * 24)
        except NotFoundError:
            return 200
        except APIError as exc:
            return exc.status_code or 503
        return 200

    def studio(self) -> Studio:
        with _studio_lock:
            return self._studio_for(self.key, self.cfg.lyzr_agent_api_url.rstrip("/"), self.cfg.lyzr_timeout_seconds)

    def _agent_id(self, d: AgentDef, fresh: bool) -> str:
        """Reuse the registered agent unless its definition, schema or model changed."""
        cfg, instructions = self.cfg, d.instructions + COMMON
        provider = parse_model(self.model)[0].value
        credential = (not self.own and cfg.lyzr_llm_credential_id) or self.CREDENTIALS.get(provider)
        if not credential:
            raise CallFailed(f"Set LYZR_LLM_CREDENTIAL_ID to your Lyzr credential for {provider}")
        # Agents belong to one Lyzr account, so a person's own key gets its own set.
        account = [hashlib.sha256(self.key.encode()).hexdigest()] if self.own and self.key != cfg.lyzr_api_key else []
        digest = hashlib.sha256(json.dumps(
            [d.name, d.role, d.goal, instructions, self.model, credential,
             ResponseSchemaBuilder.to_json_schema(d.output), *account], sort_keys=True).encode()).hexdigest()
        where = (LyzrAgent.agent_key == d.key, LyzrAgent.config_hash == digest,
                 LyzrAgent.base_url == cfg.lyzr_agent_api_url)
        with _register_lock, SessionLocal() as db:
            if fresh:
                db.execute(delete(LyzrAgent).where(*where))
                db.commit()
            row = db.scalar(select(LyzrAgent).where(*where))
            if row:
                return row.lyzr_agent_id
            agent = self.studio().create_agent(
                name=d.name, provider=self.model, role=d.role, goal=d.goal, instructions=instructions,
                temperature=0.0, top_p=1.0, response_model=d.output, store_messages=False,
                llm_credential_id=credential,
                description="Prepares insurance submissions for human underwriters. Makes no decisions.")
            db.add(LyzrAgent(agent_key=d.key, config_hash=digest, base_url=cfg.lyzr_agent_api_url,
                             lyzr_agent_id=agent.id))
            db.commit()
            return agent.id

    def ask(self, d: AgentDef, prompt: str, session_id: str) -> Reply:
        try:
            self.agent_id = self._agent_id(d, self.stale)
            # Fetched without response_model so run() returns the untouched reply for the audit trail.
            reply = self.studio().get_agent(self.agent_id).run(prompt, session_id=session_id, user_id="tarnfield-backend")
            return Reply(reply.response or "")
        except NotFoundError as exc:  # deleted in Lyzr Studio since we registered it: register again, once
            first, self.stale = not self.stale, True
            raise CallFailed(f"Agent not found on Lyzr: {exc}", retry=first, wait=False) from exc
        except (RateLimitError, TimeoutError) as exc:
            raise CallFailed(f"{type(exc).__name__}: {exc}", retry=True) from exc
        except APIError as exc:
            raise CallFailed(f"APIError: {exc}", retry=exc.status_code is None or exc.status_code >= 500) from exc
        except LyzrError as exc:  # authentication or validation: retrying cannot help
            raise CallFailed(f"{type(exc).__name__}: {exc}") from exc


class OpenAIAgents:
    """OpenAI Agents SDK (openai-agents)."""
    label, key_name = "OpenAI Agents SDK", "OPENAI_API_KEY"
    URL = "https://api.openai.com/v1"

    def __init__(self, cfg: Settings, model: str):
        self.cfg, self.key, self.model = cfg, cfg.openai_api_key, model
        self.url = cfg.openai_base_url or self.URL
        self.live = self.url == self.URL

    def ask(self, d: AgentDef, prompt: str, session_id: str) -> Reply:
        import openai
        from agents import Agent, AgentOutputSchema, ModelSettings, RunConfig, Runner
        from agents.exceptions import ModelRefusalError
        from agents.models.openai_provider import OpenAIProvider

        class Untouched(AgentOutputSchema):
            def validate_json(self, json_str: str):
                return json_str  # gateway.py checks it, and the audit trail keeps what was really said

        async def go():
            async with openai.AsyncOpenAI(api_key=self.key, base_url=self.url, max_retries=0,
                                          timeout=self.cfg.lyzr_timeout_seconds) as client:
                agent = Agent(name=d.name, instructions=system_prompt(d), model=self.model,
                              output_type=Untouched(d.output), model_settings=ModelSettings(store=False))
                # Tracing would send a copy of the documents to OpenAI's dashboard.
                return await Runner.run(agent, prompt, max_turns=1, run_config=RunConfig(
                    model_provider=OpenAIProvider(openai_client=client, use_responses=True), tracing_disabled=True))
        try:
            return Reply(str(asyncio.run(go()).final_output or ""))
        except ModelRefusalError as exc:
            raise failed(exc, retry=False) from exc
        except openai.RateLimitError as exc:  # the same status means "slow down" and "no credit left"
            raise failed(exc, exc.status_code, retry=exc.code != "insufficient_quota") from exc
        except openai.APIStatusError as exc:
            raise failed(exc, exc.status_code) from exc
        except openai.APIConnectionError as exc:  # includes timeouts
            raise failed(exc) from exc


def without_extra_keys_rule(schema):
    """Gemini rejects additionalProperties in a schema. gateway.py still refuses replies with extra keys."""
    if isinstance(schema, dict):
        return {k: without_extra_keys_rule(v) for k, v in schema.items() if k != "additionalProperties"}
    return [without_extra_keys_rule(v) for v in schema] if isinstance(schema, list) else schema


class GoogleADK:
    """Google Agent Development Kit (google-adk) with Gemini."""
    label, key_name = "Google ADK", "GOOGLE_API_KEY"
    URL = "https://generativelanguage.googleapis.com"

    def __init__(self, cfg: Settings, model: str):
        self.cfg, self.key, self.model = cfg, cfg.google_api_key, model
        self.url = cfg.google_base_url or self.URL
        self.live = self.url == self.URL

    def ask(self, d: AgentDef, prompt: str, session_id: str) -> Reply:
        from google.adk.agents import LlmAgent
        from google.adk.models import Gemini
        from google.adk.runners import InMemoryRunner
        from google.genai import errors, types

        async def go():
            text = system_prompt(d)
            agent = LlmAgent(
                name=f"tarnfield_{d.key}", output_schema=without_extra_keys_rule(d.output.model_json_schema()),
                instruction=lambda _: text,  # as a function, so ADK does not treat {braces} in it as variables
                model=Gemini(model=self.model, base_url=self.url, client_kwargs={"api_key": self.key, "vertexai": False}),
                generate_content_config=types.GenerateContentConfig(temperature=0.0))
            async with InMemoryRunner(agent=agent, app_name="tarnfield") as runner:
                await runner.session_service.create_session(app_name="tarnfield", user_id="tarnfield-backend", session_id=session_id)
                out, served, problem = "", "", ""
                async for e in runner.run_async(user_id="tarnfield-backend", session_id=session_id,
                                                new_message=types.Content(role="user", parts=[types.Part(text=prompt)])):
                    if e.error_code:
                        # ADK reports a failed request here first and raises the real error right after.
                        problem = f"Gemini stopped: {e.error_code} {e.error_message or ''}".strip()
                    served = e.model_version or served
                    if e.is_final_response() and e.content:
                        out += "".join(p.text for p in e.content.parts or [] if p.text and not p.thought)
                if problem:  # nothing was raised, so the model itself stopped: cut off or refused
                    raise CallFailed(problem)
                return Reply(out, served)
        try:
            return asyncio.run(asyncio.wait_for(go(), self.cfg.lyzr_timeout_seconds))
        except errors.APIError as exc:
            raise failed(exc, exc.code) from exc
        except asyncio.TimeoutError as exc:
            raise CallFailed("Timeout: Gemini did not answer in time", retry=True) from exc


class Claude:
    """Claude through the official anthropic SDK. One question, one structured answer, no tools."""
    label, key_name = "Claude", "ANTHROPIC_API_KEY"
    URL = "https://api.anthropic.com"

    def __init__(self, cfg: Settings, model: str):
        self.cfg, self.key, self.model = cfg, cfg.anthropic_api_key, model
        self.url = cfg.claude_base_url or self.URL
        self.live = self.url == self.URL

    def ask(self, d: AgentDef, prompt: str, session_id: str) -> Reply:
        import anthropic
        try:
            # max_retries=0: gateway.py retries, so that every attempt is recorded.
            with anthropic.Anthropic(api_key=self.key, base_url=self.url, max_retries=0,
                                     timeout=self.cfg.lyzr_timeout_seconds) as client:
                with client.beta.messages.stream(
                        model=self.model, max_tokens=64000, system=system_prompt(d),
                        messages=[{"role": "user", "content": prompt}],
                        output_config={"effort": "medium", "format": {
                            "type": "json_schema", "schema": anthropic.transform_schema(d.output)}},
                        # If a safety check declines the request, another Claude model answers instead.
                        betas=["server-side-fallback-2026-07-01"], fallbacks="default") as stream:
                    m = stream.get_final_message()
        except anthropic.APIStatusError as exc:
            raise failed(exc, exc.status_code) from exc
        except anthropic.APIConnectionError as exc:  # includes timeouts
            raise failed(exc) from exc
        if m.stop_reason != "end_turn":  # refused, cut off, or never matched the schema
            raise CallFailed(f"Claude stopped: {m.stop_reason}", retry=m.stop_reason == "schema_enforcement_failed")
        return Reply("".join(b.text for b in m.content if b.type == "text"), m.model)


PLATFORMS = {"lyzr": Lyzr, "openai": OpenAIAgents, "google": GoogleADK, "claude": Claude}
