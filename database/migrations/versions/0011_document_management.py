"""SA-41/SA-42 official document publication workflow and stored file versions."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0011_document_management"
down_revision = "0010_appointment_booking"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("document_management_schema.sql")


def downgrade() -> None:
    # PostgreSQL cannot remove the 'docx' value from document_format; it stays harmlessly.
    op.execute("DROP TABLE IF EXISTS source_document_file")
    op.execute("DROP INDEX IF EXISTS source_document_publication_idx")
    op.execute("""
        ALTER TABLE source_document
            DROP CONSTRAINT IF EXISTS source_document_published_at_check,
            DROP CONSTRAINT IF EXISTS source_document_withdrawn_at_check,
            DROP COLUMN IF EXISTS publication_status,
            DROP COLUMN IF EXISTS created_by,
            DROP COLUMN IF EXISTS updated_by,
            DROP COLUMN IF EXISTS published_at,
            DROP COLUMN IF EXISTS published_by,
            DROP COLUMN IF EXISTS withdrawn_at,
            DROP COLUMN IF EXISTS withdrawn_by
    """)
    op.execute("DROP TYPE IF EXISTS publication_status")
