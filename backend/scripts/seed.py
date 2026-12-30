"""Creates roles, demo users and guide v1. With --samples it also loads scenarios 1-5 and runs the agents.

Safe to run again: existing rows are left alone.
"""
import argparse
import re
import sys
from pathlib import Path

from sqlalchemy import select

from app.agents.gateway import AgentGateway
from app.config import get_settings
from app.db import SessionLocal
from app.intake import add_documents, begin_assessment, create_submission
from app.models import AppetiteRule, Assessment, Broker, GuideVersion, Permission, Role, Submission, User, now
from app.rules.appetite import DEFAULT_SETTINGS
from app.rules.guide_data import RULES
from app.security import ROLES, hash_password

USERS = [("assistant", "Imani Brooks"), ("underwriter", "Theo Marsh"), ("senior_underwriter", "Renata Vance"),
         ("cuo", "Callum Strand"), ("admin", "Noor Haddad")]
BROKERS = {"Harbor Ridge Insurance Brokers": "submissions@harborridge.example", "Northgate Commercial Brokers": "newbusiness@northgate.example",
           "Summit Lane Insurance Agency": "team@summitlane.example"}
SAMPLES = Path(__file__).parents[2] / "samples"
SAMPLE_BROKER = {"1": 0, "2": 1, "3": 0, "4": 2, "5": 1}


def seed_core(db, password: str) -> None:
    perms = {}
    for key in sorted({p for r in ROLES.values() for p in r[2]}):
        perms[key] = db.scalar(select(Permission).where(Permission.key == key)) or Permission(key=key)
        db.add(perms[key])
    for key, (name, rank, keys) in ROLES.items():
        role = db.scalar(select(Role).where(Role.key == key)) or Role(key=key)
        role.name, role.authority_rank, role.permissions = name, rank, [perms[k] for k in keys]
        db.add(role)
    db.flush()
    for role_key, name in USERS:
        email = f"{name.split()[0].lower()}@tarnfield.example"
        if not db.scalar(select(User).where(User.email == email)):
            db.add(User(email=email, name=name, password_hash=hash_password(password),
                        role_id=db.scalar(select(Role.id).where(Role.key == role_key))))
    for name, email in BROKERS.items():
        if not db.scalar(select(Broker).where(Broker.name == name)):
            db.add(Broker(name=name, email=email))
    if not db.scalar(select(GuideVersion)):
        g = GuideVersion(version=1, status="draft", settings=DEFAULT_SETTINGS, notes="Fictional demonstration guide")
        g.rules = [AppetiteRule(**r) for r in RULES]
        db.add(g)
        db.flush()
        g.status, g.published_at = "published", now()
    db.commit()


def seed_samples(db) -> None:
    if not (agents := AgentGateway()).configured:
        sys.exit(f"{agents.platform.key_name} is not set. Samples are only loaded when real agents can process them.")
    brokers = list(BROKERS)
    for folder in sorted(p for p in SAMPLES.iterdir() if p.is_dir() and re.match("[1-5]-", p.name)):
        sub = create_submission(db, brokers[SAMPLE_BROKER[folder.name[0]]], "", None)
        add_documents(db, sub, [(f.name, f.read_bytes()) for f in sorted(folder.iterdir())], None)
        print(sub.reference, folder.name, "assessment", begin_assessment(db, sub, "Sample data"))
    from app.agents.pipeline import runner
    runner.shutdown(wait=True)
    db.expire_all()
    for a, s in db.execute(select(Assessment, Submission).join(Submission, Submission.id == Assessment.submission_id)):
        print(s.reference, s.business_name, "|", a.status, s.stage, s.priority, s.appetite_status, s.tiv_status, a.error[:200])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--samples", action="store_true")
    args = ap.parse_args()
    if len(get_settings().demo_password) < 10:
        sys.exit("Set DEMO_PASSWORD (10+ characters) in backend/.env first")
    with SessionLocal() as session:
        seed_core(session, get_settings().demo_password)
        if args.samples:
            seed_samples(session)
    print("Seed complete")
