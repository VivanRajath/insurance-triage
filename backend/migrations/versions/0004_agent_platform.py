"""every agent run records which platform ran it

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Every run before this column existed was made on Lyzr.
    op.add_column("agent_executions", sa.Column("platform", sa.String(20), nullable=False, server_default="lyzr"))


def downgrade() -> None:
    op.drop_column("agent_executions", "platform")
