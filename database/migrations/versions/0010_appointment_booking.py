"""Add interviewer availability and candidate appointment reservations."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0010_appointment_booking"
down_revision = "0009_application_null_campaign"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("appointment_booking_schema.sql")


def downgrade() -> None:
    op.drop_table("appointment")
    op.drop_table("appointment_slot")
