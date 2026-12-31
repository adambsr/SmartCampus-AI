"""SA-86 detailed fee schedules and administrative review, preserving legacy tariffs."""
from alembic import op
from migrations.sql_file import run_sql_file

revision = '0026_payment_schedules'
down_revision = '0025_catalogue_management'
branch_labels = None
depends_on = None


def upgrade():
    run_sql_file('payment_schedules_schema.sql')


def downgrade():
    for table in ('fee_installment', 'fee_payment_plan', 'fee_schedule_program', 'fee_schedule'):
        op.drop_table(table)
    op.execute('DROP FUNCTION validate_fee_schedule_institution()')
