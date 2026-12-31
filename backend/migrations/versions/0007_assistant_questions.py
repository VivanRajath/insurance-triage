"""every question to the assistant, with the records it was given and its exact reply

Revision ID: 0007
Revises: 0006
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    def text(name, size=None):
        return sa.Column(name, sa.String(size) if size else sa.Text, nullable=False)
    op.create_table(
        "assistant_questions", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
        text("conversation", 40), text("question"), sa.Column("focus", JSONB, nullable=False), text("status", 20), sa.Column("answer", JSONB),
        text("platform", 20), sa.Column("live", sa.Boolean, nullable=False), text("lyzr_agent_id", 100), text("session_id", 80), text("model", 80),
        text("agent_version", 40), sa.Column("attempts", JSONB, nullable=False), text("input_text"), text("raw_output"), text("error"),
        sa.Column("duration_ms", sa.Integer, nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_assistant_questions_user_id", "assistant_questions", ["user_id"])
    op.create_index("ix_assistant_questions_conversation", "assistant_questions", ["conversation"])
    op.execute("CREATE TRIGGER assistant_questions_append_only BEFORE UPDATE OR DELETE ON assistant_questions "
               "FOR EACH ROW EXECUTE FUNCTION refuse_change()")
    op.execute("CREATE TRIGGER assistant_questions_no_truncate BEFORE TRUNCATE ON assistant_questions "
               "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()")


def downgrade() -> None:
    op.drop_table("assistant_questions")
