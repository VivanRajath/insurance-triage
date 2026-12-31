"""Client records: one per insured business, holding every submission made for it.

A client is a record, not a login. The tax number (FEIN) decides first, then the name. Two businesses with the same
name and different tax numbers stay apart, and when it is not clear which client is meant, a person chooses."""
import re

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from . import audit
from .models import Client, Submission, User


def name_key(name: str) -> str:
    """"Kestrel Distribution, Inc." and "KESTREL DISTRIBUTION INC" are the same name. "... LLC" is another one."""
    return " ".join(re.sub(r"[^a-z0-9 ]", "", re.sub(r"[-/]", " ", name.lower().replace("&", " and "))).split())


def tax_number(fein: str) -> str:
    d = re.sub(r"\D", "", fein or "")
    return f"{d[:2]}-{d[2:]}" if len(d) == 9 else ""


def lock(db: Session) -> None:
    """Two submissions for a new business at once must not create it twice. Same lock as the audit chain, so the two
    can never wait for each other."""
    db.flush()
    db.execute(text("SELECT pg_advisory_xact_lock(740011)"))


def find(db: Session, name: str, fein: str) -> tuple[Client | None, bool]:
    """(the client, is it unclear). Call lock() first."""
    if fein and (c := db.scalar(select(Client).where(Client.fein == fein))):
        return c, False
    same = db.scalars(select(Client).where(Client.name_key == name_key(name)).order_by(Client.id)).all()
    if fein:
        same = [c for c in same if not c.fein]
    return (same[0], False) if len(same) == 1 else (None, len(same) > 1)


def create(db: Session, name: str, fein: str = "", email: str = "", user: User | None = None) -> Client:
    c = Client(name=name[:200], name_key=name_key(name)[:200], fein=fein, email=email, created_by_id=user.id if user else None)
    db.add(c)
    db.flush()
    audit.record(db, "client.created", f"Client {c.reference} created: {c.name}", user=user, data={"client_id": c.id, "fein": fein})
    return c


def assign(db: Session, sub: Submission, c: Client, why: str, user: User | None = None) -> None:
    before, sub.client_id = sub.client_id, c.id
    audit.record(db, "submission.client", f"Filed under client {c.reference}, {c.name}. {why}", submission_id=sub.id, user=user,
                 data={"client_id": c.id, "previous_client_id": before})


def attach(db: Session, sub: Submission, name: str, fein: str = "", user: User | None = None) -> str:
    """Files a submission under its client, creating the client when it is new. Returns a point for a person to check, or ""."""
    lock(db)
    fein = tax_number(fein)
    if sub.client_id:  # chosen by a person or by an earlier assessment: never moved silently
        c = db.get(Client, sub.client_id)
        if c.fein and fein and c.fein != fein:
            return f"The application gives FEIN {fein}, but client {c.reference}, {c.name}, has {c.fein}."
        if name_key(name) != c.name_key and not (fein and fein == c.fein):
            return f'The application names "{name}", but this submission is filed under client {c.reference}, {c.name}.'
        if fein and not c.fein:
            owner = db.scalar(select(Client).where(Client.fein == fein))
            if owner:
                return f"FEIN {fein} belongs to client {owner.reference}, {owner.name}, but this submission is filed under {c.reference}."
            c.fein = fein
            audit.record(db, "client.changed", f"FEIN {fein} added to client {c.reference} from its application", submission_id=sub.id,
                         data={"client_id": c.id})
        return ""
    c, unclear = find(db, name, fein)
    if unclear:
        return f'More than one client is called "{name}". Choose the right one.'
    if c:
        assign(db, sub, c, "Same FEIN." if fein and c.fein == fein else "Same name.", user)
        if fein and not c.fein:
            return attach(db, sub, name, fein, user)
        return ""
    twin = db.scalar(select(Client).where(Client.name_key == name_key(name)))
    assign(db, sub, create(db, name, fein, user=user), "New client.", user)
    return f"Client {twin.reference} has the same name but another FEIN ({twin.fein}), so a separate client was created." if twin else ""
