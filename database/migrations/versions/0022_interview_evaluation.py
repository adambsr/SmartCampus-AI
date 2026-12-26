"""Persist versioned SA-80 interview evaluations and reviews."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0022_interview_evaluation"
down_revision = "0021_interview_delivery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("interview_evaluation_schema.sql")


def downgrade() -> None:
    op.execute("DROP TABLE interview_evaluation_review, interview_evaluation")
    op.execute("DROP FUNCTION prevent_completed_interview_evaluation_change()")
