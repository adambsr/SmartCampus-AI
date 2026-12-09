"""SA-48 document change log: trigger-filled history of source_document changes."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0014_document_changes"
down_revision = "0013_vector_store"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("document_changes_schema.sql")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS source_document_change_log ON source_document")
    op.execute("DROP FUNCTION IF EXISTS log_document_change()")
    op.execute("DROP TABLE IF EXISTS document_change")
    op.execute("DROP TYPE IF EXISTS document_change_type")
