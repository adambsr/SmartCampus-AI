"""SA-71 official study plans: program_study_plan and program_subject."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0017_study_plans"
down_revision = "0016_grounded_message_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("study_plans_schema.sql")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS program_subject")
    op.execute("DROP TABLE IF EXISTS program_study_plan")
