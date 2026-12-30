"""The only module that talks to Lyzr. Uses lyzr-adk 0.1.13 as published.

SDK calls used: Studio(api_key, env, timeout), studio.create_agent(..., response_model=...),
studio.get_agent(id), agent.run(message, session_id, user_id).
"""
import hashlib
import json
import logging
import threading
import time
import uuid
from dataclasses import dataclass, field
from functools import lru_cache

from lyzr import Studio
from lyzr.exceptions import APIError, LyzrError, NotFoundError, RateLimitError, TimeoutError
from lyzr.structured import ResponseSchemaBuilder
from lyzr.urls import ServiceURLs
from pydantic import BaseModel, ValidationError
from sqlalchemy import delete, select

from ..config import LYZR_PROD_URL, get_settings
from ..db import SessionLocal
from ..models import LyzrAgent
from .definitions import COMMON, AgentDef

log = logging.getLogger(__name__)
_register_lock, _studio_lock = threading.Lock(), threading.Lock()


@dataclass
class AgentResult:
    agent_key: str
    target: str
    status: str  # succeeded | failed | not_configured
    live: bool
    input_text: str
    output: BaseModel | None = None
    raw_output: str = ""
    error: str = ""
    lyzr_agent_id: str = ""
    session_id: str = ""
    model: str = ""
    attempts: list = field(default_factory=list)
    duration_ms: int = 0


class BadOutput(Exception):
    def __init__(self, message: str, raw: str):
        super().__init__(message)
        self.raw = raw


def parse_strict(raw: str, model: type[BaseModel]) -> BaseModel:
    """Deliberately not the SDK's ResponseParser: that one runs json_repair, which can turn a reply
    that was cut off halfway into valid JSON with locations silently missing."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        return model.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in exc.errors()[:6])
        raise BadOutput(problems, raw) from exc


@lru_cache(maxsize=2)
def _studio_for(api_key: str, url: str, timeout: int) -> Studio:
    """One client per process: building a Studio takes about three seconds."""
    env = "prod" if url == LYZR_PROD_URL else ServiceURLs(agent_api=url, rag_api=url, rai_api=url)
    return Studio(api_key=api_key, env=env, timeout=timeout)


class LyzrGateway:
    def __init__(self):
        self.cfg = get_settings()

    @property
    def configured(self) -> bool:
        return bool(self.cfg.lyzr_api_key)

    def studio(self) -> Studio:
        with _studio_lock:
            return _studio_for(self.cfg.lyzr_api_key, self.cfg.lyzr_agent_api_url.rstrip("/"), self.cfg.lyzr_timeout_seconds)

    def _agent_id(self, d: AgentDef, fresh: bool = False) -> str:
        """Reuse the registered agent unless its definition, schema or model changed."""
        cfg, instructions = self.cfg, d.instructions + COMMON
        digest = hashlib.sha256(json.dumps(
            [d.name, d.role, d.goal, instructions, cfg.lyzr_model, cfg.lyzr_llm_credential_id,
             ResponseSchemaBuilder.to_json_schema(d.output)], sort_keys=True).encode()).hexdigest()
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
                name=d.name, provider=cfg.lyzr_model, role=d.role, goal=d.goal, instructions=instructions,
                temperature=0.0, top_p=1.0, response_model=d.output, store_messages=False,
                llm_credential_id=cfg.lyzr_llm_credential_id,
                description="Prepares insurance submissions for human underwriters. Makes no decisions.")
            db.add(LyzrAgent(agent_key=d.key, config_hash=digest, base_url=cfg.lyzr_agent_api_url,
                             lyzr_agent_id=agent.id))
            db.commit()
            return agent.id

    def run(self, d: AgentDef, message: str, target: str = "") -> AgentResult:
        """Never raises: a failure is a result, so the pipeline must deal with it openly."""
        res = AgentResult(d.key, target, "failed", self.cfg.lyzr_is_live, message, model=self.cfg.lyzr_model)
        if not self.configured:
            res.status, res.error = "not_configured", "LYZR_API_KEY is not set, so this agent did not run."
            return res
        started, prompt, fresh = time.monotonic(), message, False
        for attempt in range(1, self.cfg.lyzr_max_attempts + 1):
            t0, retry, wait = time.monotonic(), False, 0.0
            res.session_id = f"tarnfield-{uuid.uuid4()}"  # one session per attempt: no memory carries over
            try:
                res.lyzr_agent_id = self._agent_id(d, fresh)
                # Fetched without response_model so run() returns the untouched reply for the audit trail.
                agent = self.studio().get_agent(res.lyzr_agent_id)
                reply = agent.run(prompt, session_id=res.session_id, user_id="tarnfield-backend")
                res.raw_output = reply.response or ""
                res.output = parse_strict(res.raw_output, d.output)
                res.status, res.error = "succeeded", ""
            except BadOutput as exc:
                res.error, retry = f"Reply did not match the required structure: {exc}", True
                prompt = f"{message}\n\nYour previous reply was rejected: {exc}\nReturn the complete JSON object."
            except NotFoundError as exc:  # deleted in Lyzr Studio since we registered it
                res.error, retry, fresh = f"Agent not found on Lyzr: {exc}", not fresh, True
            except (RateLimitError, TimeoutError) as exc:
                res.error, retry, wait = f"{type(exc).__name__}: {exc}", True, 2.0 ** attempt
            except APIError as exc:
                res.error = f"APIError: {exc}"
                retry, wait = exc.status_code is None or exc.status_code >= 500, 2.0 ** attempt
            except LyzrError as exc:  # authentication or validation: retrying cannot help
                res.error = f"{type(exc).__name__}: {exc}"
            except Exception as exc:
                log.exception("Unexpected failure in agent %s", d.key)
                res.error = f"{type(exc).__name__}: {exc}"
            res.attempts.append({"attempt": attempt, "ok": res.status == "succeeded", "error": res.error,
                                 "ms": int((time.monotonic() - t0) * 1000)})
            if res.status == "succeeded" or not retry:
                break
            if attempt < self.cfg.lyzr_max_attempts:
                time.sleep(wait)
        res.duration_ms = int((time.monotonic() - started) * 1000)
        return res
