"""SA-78 question bank and versioned scoring criteria."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0020_interview_question_bank"
down_revision = "0019_agent_action_confirmation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("interview_question_bank_schema.sql")


def downgrade() -> None:
    op.drop_table("interview_question_version")
    op.drop_table("interview_question")
