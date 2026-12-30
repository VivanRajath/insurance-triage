"""Runs one agent on the chosen platform: retries, checks the reply and reports every attempt."""
import logging
import time
import uuid
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import BaseModel, ValidationError

from ..config import get_settings
from .definitions import AgentDef
from .platforms import PLATFORMS, CallFailed

log = logging.getLogger(__name__)


@dataclass
class AgentResult:
    agent_key: str
    target: str
    status: str  # succeeded | failed | not_configured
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
    def __init__(self, platform: str = ""):
        self.cfg = get_settings()
        self.name = platform or self.cfg.agent_platform
        self.make = PLATFORMS[self.name]
        self.platform = self.make(self.cfg)

    @property
    def configured(self) -> bool:
        return bool(self.platform.key)

    def run(self, d: AgentDef, message: str, target: str = "") -> AgentResult:
        """Never raises: a failure is a result, so the pipeline must deal with it openly."""
        platform = self.make(self.cfg)  # calls run in parallel, so each gets its own
        res = AgentResult(d.key, target, "failed", platform.live, message, self.name, model=platform.model)
        if not platform.key:
            res.status, res.error = "not_configured", f"{platform.key_name} is not set, so this agent did not run."
            return res
        with getattr(platform, "slots", None) or nullcontext():  # waiting for a turn is not counted as run time
            return self._attempts(platform, d, message, res)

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
            res.lyzr_agent_id = getattr(platform, "agent_id", "")
            res.attempts.append({"attempt": attempt, "ok": res.status == "succeeded", "error": res.error,
                                 "ms": int((time.monotonic() - t0) * 1000)})
            if res.status == "succeeded" or not retry:
                break
            if attempt < self.cfg.lyzr_max_attempts:
                time.sleep(wait)
        res.duration_ms = int((time.monotonic() - started) * 1000)
        return res
