"""SA-72 immutable equivalence reports and decisions."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0018_equivalence_report"
down_revision = "0017_study_plans"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("equivalence_report_schema.sql")


def downgrade() -> None:
    op.execute("DROP TABLE equivalence_report_decision, equivalence_report")
    op.execute("DROP FUNCTION prevent_equivalence_report_change()")
    op.execute("ALTER TABLE equivalence_request DROP COLUMN target_track, DROP COLUMN target_year")
