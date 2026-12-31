"""which runs and questions used the person's own agent key (never the key itself)

Revision ID: 0008
Revises: 0007
"""
import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for table in ("assessments", "assistant_questions"):
        op.add_column(table, sa.Column("own_key", sa.Boolean, nullable=False, server_default=sa.false()))


def downgrade() -> None:
    for table in ("assessments", "assistant_questions"):
        op.drop_column(table, "own_key")
