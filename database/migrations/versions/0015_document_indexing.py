"""SA-49 automatic indexing: a job queue filled from the SA-48 change log."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0015_document_indexing"
down_revision = "0014_document_changes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("document_indexing_schema.sql")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS document_change_queue_index_job ON document_change")
    op.execute("DROP FUNCTION IF EXISTS queue_document_index_job()")
    op.execute("DROP TABLE IF EXISTS document_index_job")
    op.execute("DROP TYPE IF EXISTS index_job_status")
