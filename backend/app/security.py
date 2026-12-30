import hashlib
import hmac
import secrets
from datetime import timedelta

import jwt
from fastapi import Cookie, Depends, HTTPException
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import User, now

COOKIE = "tarnfield_session"

ROLES = {  # key: (name, authority rank, permissions)
    "assistant": ("Underwriting Assistant", 0, ["submission.read", "submission.create", "submission.process",
                  "submission.assign", "field.correct", "tiv.verify", "clarification.edit", "clarification.approve"]),
    "underwriter": ("Underwriter", 1, ["submission.read", "submission.create", "submission.process",
                    "submission.assign", "field.correct", "finding.override", "tiv.verify", "clarification.edit",
                    "clarification.approve", "decision.make"]),
    "admin": ("Administrator", 0, ["submission.read", "guide.edit", "user.read"]),
}
ROLES["senior_underwriter"] = ("Senior Underwriter", 2, ROLES["underwriter"][2])
ROLES["cuo"] = ("Chief Underwriting Officer", 3, ROLES["underwriter"][2])


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()
    return hmac.compare_digest(got, digest)


def _secret() -> str:
    secret = get_settings().jwt_secret
    if len(secret) < 32:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters (see backend/.env.example)")
    return secret


def make_token(user: User) -> str:
    exp = now() + timedelta(hours=get_settings().session_hours)
    return jwt.encode({"sub": str(user.id), "exp": exp}, _secret(), algorithm="HS256")


def current_user(tarnfield_session: str | None = Cookie(None), db: Session = Depends(get_db)) -> User:
    try:
        claims = jwt.decode(tarnfield_session or "", _secret(), algorithms=["HS256"])
    except jwt.PyJWTError:
        raise HTTPException(401, "Please sign in")
    user = db.get(User, int(claims["sub"]))
    if not user or not user.active:
        raise HTTPException(401, "Please sign in")
    return user


def permissions(user: User) -> set[str]:
    return {p.key for p in user.role.permissions}


def require(permission: str):
    def dep(user: User = Depends(current_user)) -> User:
        if permission not in permissions(user):
            raise HTTPException(403, f"Your role ({user.role.name}) cannot do this")
        return user
    return dep
