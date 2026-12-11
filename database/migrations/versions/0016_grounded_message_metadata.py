"""SA-55 grounded conversation message metadata."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0016_grounded_message_metadata"
down_revision = "0015_document_indexing"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("grounded_message_metadata_schema.sql")


def downgrade() -> None:
    op.execute("ALTER TABLE conversation_message DROP COLUMN grounding")
