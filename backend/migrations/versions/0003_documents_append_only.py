"""original documents are append-only, like the other history tables

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE TRIGGER documents_append_only BEFORE UPDATE OR DELETE ON documents "
               "FOR EACH ROW EXECUTE FUNCTION refuse_change()")
    op.execute("CREATE TRIGGER documents_no_truncate BEFORE TRUNCATE ON documents "
               "FOR EACH STATEMENT EXECUTE FUNCTION refuse_change()")


def downgrade() -> None:
    op.execute("DROP TRIGGER documents_no_truncate ON documents")
    op.execute("DROP TRIGGER documents_append_only ON documents")
