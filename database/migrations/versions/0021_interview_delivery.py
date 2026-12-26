"""Persist candidate interview attempts and pinned question turns."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0021_interview_delivery"
down_revision = "0020_interview_question_bank"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("interview_delivery_schema.sql")


def downgrade() -> None:
    op.drop_table("interview_turn")
    op.drop_table("interview_attempt")
