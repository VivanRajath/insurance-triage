"""one client record per insured business, and every submission filed under one

Revision ID: 0006
Revises: 0005
"""
import re

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("name_key", sa.String(200), nullable=False),
        sa.Column("fein", sa.String(20), nullable=False),
        sa.Column("email", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by_id", sa.Integer, sa.ForeignKey("users.id"), nullable=True))
    op.create_index("ix_clients_name_key", "clients", ["name_key"])
    op.create_index("ix_clients_created_by_id", "clients", ["created_by_id"])
    op.create_index("one_client_per_fein", "clients", ["fein"], unique=True, postgresql_where=sa.text("fein <> ''"))
    op.add_column("submissions", sa.Column("client_id", sa.Integer, sa.ForeignKey("clients.id"), nullable=True))
    op.create_index("ix_submissions_client_id", "submissions", ["client_id"])

    # File what is already here, by the same rules as app/clients.py: tax number first, then name.
    db = op.get_bind()
    seen: list[dict] = []
    for sid, name, received, fein in db.execute(sa.text("""
            SELECT s.id, s.business_name, s.received_at, (SELECT f.value FROM extracted_fields f WHERE f.assessment_id = s.current_assessment_id
                AND f.entity = 'business' AND f.name = 'fein' AND f.verification IN ('matched', 'human_corrected') ORDER BY f.id LIMIT 1)
            FROM submissions s WHERE s.business_name <> 'Name pending extraction' ORDER BY s.id""")).all():
        digits = re.sub(r"\D", "", fein or "")
        fein = f"{digits[:2]}-{digits[2:]}" if len(digits) == 9 else ""
        key = " ".join(re.sub(r"[^a-z0-9 ]", "", re.sub(r"[-/]", " ", name.lower().replace("&", " and "))).split())
        same = [c for c in seen if fein and c["fein"] == fein] or [c for c in seen if c["key"] == key and not (fein and c["fein"])]
        if len(same) > 1:
            continue  # unclear, so a person files it
        if same:
            c = same[0]
            if fein and not c["fein"]:
                c["fein"] = fein
                db.execute(sa.text("UPDATE clients SET fein = :f WHERE id = :i"), {"f": fein, "i": c["id"]})
        else:
            cid = db.scalar(sa.text("INSERT INTO clients (name, name_key, fein, email, created_at) VALUES (:n, :k, :f, '', :t) RETURNING id"),
                            {"n": name, "k": key, "f": fein, "t": received})
            seen.append(c := {"id": cid, "key": key, "fein": fein})
        db.execute(sa.text("UPDATE submissions SET client_id = :c WHERE id = :s"), {"c": c["id"], "s": sid})


def downgrade() -> None:
    op.drop_column("submissions", "client_id")
    op.drop_table("clients")
