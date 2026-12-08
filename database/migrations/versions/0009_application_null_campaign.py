"""Prevent duplicate pre-registrations without an admission campaign."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0009_application_null_campaign"
down_revision = "0008_simplify_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("application_null_campaign_schema.sql")


def downgrade() -> None:
    op.drop_index("application_user_program_without_campaign_idx", table_name="application")
