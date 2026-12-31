"""Runs one agent on its chosen model: retries, checks the reply and reports every attempt."""
import logging
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, ValidationError

from ..config import get_settings
from .definitions import AGENTS, AgentDef, split_model
from .platforms import PLATFORMS, CallFailed

log = logging.getLogger(__name__)


@dataclass
class AgentResult:
    agent_key: str
    target: str
    status: str  # succeeded | failed | not_configured | busy
    live: bool
    input_text: str
    platform: str = "lyzr"
    output: BaseModel | None = None
    raw_output: str = ""
    error: str = ""
    lyzr_agent_id: str = ""
    session_id: str = ""
    model: str = ""
    attempts: list = field(default_factory=list)
    duration_ms: int = 0
    recorded_at: datetime | None = None  # only for saved replies, see recorded.py
    agent_version: str = ""


class BadOutput(Exception):
    pass


def parse_strict(raw: str, model: type[BaseModel]) -> BaseModel:
    """Deliberately not the Lyzr SDK's ResponseParser: that one runs json_repair, which can turn a reply
    that was cut off halfway into valid JSON with locations silently missing."""
    text = raw.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[-1].rsplit("```", 1)[0]
    try:
        return model.model_validate_json(text)
    except ValidationError as exc:
        problems = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'reply'}: {e['msg']}" for e in exc.errors()[:6])
        raise BadOutput(problems) from exc


class AgentGateway:
    def __init__(self, model: str = "", own=None):
        """own: a person's own key and model (own_key.OwnKey). Then nothing else is tried, so their files go only where they chose."""
        self.cfg, self.own = get_settings(), own
        self.override = own.spec if own else model or self.cfg.agent_model
        if self.override:
            split_model(self.override)  # a mistake is reported here, before anything runs
        self.platform = self.make(self.models(next(iter(AGENTS.values())))[0])

    def models(self, d: AgentDef) -> tuple[str, ...]:
        return (self.override,) if self.override else d.models

    def make(self, spec: str):
        name, model = split_model(spec)
        platform = PLATFORMS[name](self.cfg, model)
        platform.name = name
        if self.own:
            platform.key, platform.own = self.own.key, True
        return platform

    @property
    def missing_key(self) -> str:
        """The key to add first when some agent has no model it could run on."""
        for d in AGENTS.values():
            options = [self.make(spec) for spec in self.models(d)]
            if not any(p.key for p in options):
                return options[0].key_name
        return ""

    @property
    def configured(self) -> bool:
        return not self.missing_key

    def run(self, d: AgentDef, message: str, target: str = "", max_wait: float | None = None) -> AgentResult:
        """Never raises: a failure is a result, so the pipeline must deal with it openly.

        Tries the agent's preferred model, then its fallbacks. Every attempt is kept, whichever model made it.
        max_wait: seconds to wait for a turn on a platform that takes one call at a time, then give up as "busy"."""
        attempts, errors = [], []
        for spec in self.models(d):
            res = self._on(self.make(spec), d, message, target, max_wait)  # calls run in parallel, so each gets its own adapter
            attempts += [{**a, "attempt": len(attempts) + i, "model": spec} for i, a in enumerate(res.attempts, 1)]
            res.attempts = attempts
            if res.status == "succeeded":
                return res
            if res.status == "busy":
                return res
            errors.append(res.error if len(self.models(d)) == 1 else f"{spec}: {res.error}")
        res.error = " Then ".join(errors)
        res.status = "failed" if attempts else "not_configured"
        return res

    def _on(self, platform, d: AgentDef, message: str, target: str, max_wait: float | None) -> AgentResult:
        res = AgentResult(d.key, target, "failed", platform.live, message, platform.name, model=platform.model)
        if not platform.key:
            res.status, res.error = "not_configured", f"{platform.key_name} is not set, so this agent did not run."
            return res
        slots = getattr(platform, "slots", None)
        if slots and not slots.acquire(timeout=max_wait):  # waiting for a turn is not counted as run time
            res.status, res.error = "busy", f"{platform.label} was still busy with other calls after {max_wait:g} seconds."
            return res
        try:
            return self._attempts(platform, d, message, res)
        finally:
            if slots:
                slots.release()

    def _attempts(self, platform, d: AgentDef, message: str, res: AgentResult) -> AgentResult:
        started, prompt = time.monotonic(), message
        for attempt in range(1, self.cfg.lyzr_max_attempts + 1):
            t0, retry, wait = time.monotonic(), False, 0.0
            res.session_id = f"tarnfield-{uuid.uuid4()}"  # one session per attempt: no memory carries over
            try:
                reply = platform.ask(d, prompt, res.session_id)
                res.raw_output, res.model = reply.text, reply.model or platform.model
                res.output = parse_strict(res.raw_output, d.output)
                res.status, res.error = "succeeded", ""
            except BadOutput as exc:
                res.error, retry = f"Reply did not match the required structure: {exc}", True
                prompt = f"{message}\n\nYour previous reply was rejected: {exc}\nReturn the complete JSON object."
            except CallFailed as exc:
                res.error, retry, wait = str(exc), exc.retry, 2.0 ** attempt if exc.wait else 0.0
            except ImportError as exc:
                res.error = f"The {platform.label} package is not installed ({exc}). Run: pip install -r requirements-platforms.txt"
            except Exception as exc:
                log.exception("Unexpected failure in agent %s", d.key)
                res.error = f"{type(exc).__name__}: {exc}"
            res.error = res.error.replace(platform.key, "[key]")  # some services repeat the key in their error, and errors are kept
            res.lyzr_agent_id = getattr(platform, "agent_id", "")
            res.attempts.append({"attempt": attempt, "ok": res.status == "succeeded", "error": res.error,
                                 "ms": int((time.monotonic() - t0) * 1000)})
            if res.status == "succeeded" or not retry:
                break
            if attempt < self.cfg.lyzr_max_attempts:
                time.sleep(wait)
        res.duration_ms = int((time.monotonic() - started) * 1000)
        return res
