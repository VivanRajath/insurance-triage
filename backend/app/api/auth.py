from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import audit, demo, own_key
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..security import COOKIE, check_password, current_user, hash_password, make_token, permissions

router = APIRouter(prefix="/api/auth", tags=["auth"])
_DUMMY = hash_password("not-a-real-account")


class Login(BaseModel):
    email: str
    password: str


def me_json(u: User) -> dict:
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role.key, "role_name": u.role.name,
            "rank": u.role.authority_rank, "permissions": sorted(permissions(u))}


@router.post("/login")
def login(body: Login, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == body.email.strip().lower()))
    valid = check_password(body.password, user.password_hash if user else _DUMMY)
    if not (user and valid and user.active):
        raise HTTPException(401, "Email or password is incorrect")
    return sign_in(user, response, db)


class DemoLogin(BaseModel):
    email: str


@router.post("/demo-login")
def demo_login(body: DemoLogin, response: Response, db: Session = Depends(get_db)):
    """One click, no password. Only while DEMO_MODE is on, and only for the seeded demo users."""
    if not get_settings().demo_mode:
        raise HTTPException(404, "Not found")
    user = db.scalar(select(User).where(User.email == body.email)) if body.email in demo.EMAILS else None
    if not (user and user.active):
        raise HTTPException(403, "This account needs a password")
    return sign_in(user, response, db)


def sign_in(user: User, response: Response, db: Session) -> dict:
    cfg = get_settings()
    response.set_cookie(COOKIE, make_token(user), httponly=True, samesite="lax", secure=cfg.cookie_secure,
                        max_age=cfg.session_hours * 3600)
    audit.record(db, "user.signed_in", f"{user.name} signed in", user=user)
    db.commit()
    return me_json(user)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE)
    own_key.forget(response)
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return me_json(user)


@router.get("/demo-accounts")
def demo_accounts(db: Session = Depends(get_db)):
    """Names for the sign-in page. Only in the demo or while DEMO_PASSWORD is set; never returns the password."""
    cfg = get_settings()
    users = db.scalars(select(User).where(User.active, User.email.in_(demo.EMAILS)).order_by(User.id)) if cfg.demo_mode or cfg.demo_password else []
    return {"one_click": cfg.demo_mode, "accounts": [{"email": u.email, "name": u.name, "role": u.role.name} for u in users]}
