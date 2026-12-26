"""Protect completed interview evaluations and review acknowledgments."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0023_interview_evaluation_append_only"
down_revision = "0022_interview_evaluation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("interview_evaluation_append_only_schema.sql")


def downgrade() -> None:
    op.execute("DROP TRIGGER interview_evaluation_review_no_truncate ON interview_evaluation_review")
    op.execute("DROP TRIGGER interview_evaluation_no_truncate ON interview_evaluation")
    op.execute("DROP FUNCTION prevent_interview_evaluation_history_truncate()")
    op.execute("DROP TRIGGER interview_evaluation_review_append_only ON interview_evaluation_review")
    op.execute("DROP FUNCTION prevent_interview_evaluation_review_change()")
    op.execute("DROP TRIGGER interview_evaluation_completed_no_delete ON interview_evaluation")
    op.execute("DROP FUNCTION prevent_completed_interview_evaluation_delete()")
