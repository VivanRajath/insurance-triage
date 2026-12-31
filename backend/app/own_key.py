"""A person's own agent key, used for their runs instead of the server's.

It is kept only in that person's browser, in an encrypted cookie that scripts cannot read. It is never written to the
database, the logs or the audit history. In the public demonstration everybody shares five accounts, so a key saved
with an account could be used by strangers."""
import base64
import hashlib
import json
import re
from dataclasses import dataclass, field
from urllib.parse import quote

import httpx
from cryptography.fernet import Fernet, InvalidToken
from fastapi import Cookie, Depends, HTTPException, Response

from .agents.definitions import split_model
from .agents.platforms import PLATFORMS
from .config import get_settings
from .models import User
from .security import _secret, current_user

COOKIE = "tarnfield_agent_key"
DEFAULT_MODELS = {"lyzr": "openai/gpt-5.2", "openai": "gpt-6.2-sol", "google": "gemini-3.5-flash-lite", "claude": "claude-opus-5-6"}


@dataclass(frozen=True)
class OwnKey:
    platform: str
    model: str
    key: str = field(repr=False)

    @property
    def spec(self) -> str:
        return f"{self.platform}:{self.model}"


def _box() -> Fernet:
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b"agent-key:" + _secret().encode()).digest()))


def save(response: Response, user: User, own: OwnKey) -> None:
    cfg = get_settings()
    sealed = _box().encrypt(json.dumps([user.id, own.platform, own.model, own.key]).encode()).decode()
    response.set_cookie(COOKIE, sealed, httponly=True, samesite="strict", secure=cfg.cookie_secure, path="/api",
                        max_age=cfg.session_hours * 3600)


def forget(response: Response) -> None:
    response.delete_cookie(COOKIE, path="/api")


def current(tarnfield_agent_key: str | None = Cookie(None), user: User = Depends(current_user)) -> OwnKey | None:
    if not tarnfield_agent_key:
        return None
    try:
        user_id, *rest = json.loads(_box().decrypt(tarnfield_agent_key.encode(), ttl=get_settings().session_hours * 3600))
    except InvalidToken:
        return None
    return OwnKey(*rest) if user_id == user.id else None  # somebody else has signed in on this browser since


def read(platform: str, model: str, key: str) -> OwnKey:
    key, model = key.strip(), model.strip() or DEFAULT_MODELS.get(platform, "")
    if platform not in PLATFORMS:
        raise HTTPException(400, "Choose the company the key belongs to.")
    if not re.fullmatch(r"[\x21-\x7e]{10,400}", key):
        raise HTTPException(400, "That does not look like a complete key. Copy it again, without spaces.")
    if not re.fullmatch(r"[A-Za-z0-9][\w./:-]{1,69}", model):
        raise HTTPException(400, "That model name is not valid.")
    try:
        split_model(f"{platform}:{model}")
    except Exception:
        raise HTTPException(400, f"{PLATFORMS[platform].label} does not offer a model called {model}.")
    return OwnKey(platform, model, key)


def check(own: OwnKey) -> None:
    """Asks the company whether it accepts the key. This looks up one record and costs nothing."""
    adapter = PLATFORMS[own.platform](get_settings(), own.model)
    label = adapter.label
    try:
        if own.platform == "lyzr":
            status = adapter.key_status(own.key)
        else:
            url, headers = {
                "openai": (adapter.url + "/models/", {"Authorization": f"Bearer {own.key}"}),
                "google": (adapter.url + "/v1beta/models/", {"x-goog-api-key": own.key}),
                "claude": (adapter.url + "/v1/models/", {"x-api-key": own.key, "anthropic-version": "2023-06-01"})}[own.platform]
            status = httpx.get(url + quote(own.model, safe=""), headers=headers, timeout=20).status_code
    except Exception as exc:  # the text of the error could contain the key, so only its type is used
        raise HTTPException(503, f"{label} could not be reached to check the key ({type(exc).__name__}). Try again.") from None
    if status in (400, 401, 403):  # Google answers 400 to a wrong key
        raise HTTPException(400, f"{label} did not accept this key. Check that it is complete and still active.")
    if status == 404:
        raise HTTPException(400, f"{label} accepted the key, but it cannot use the model {own.model}.")
    if status != 200:
        raise HTTPException(503, f"{label} could not check the key just now (error {status}). Try again.")
