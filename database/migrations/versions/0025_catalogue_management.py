"""SA-96 catalogue lifecycle, optimistic edits and audit history."""
from alembic import op
from migrations.sql_file import run_sql_file

revision = '0025_catalogue_management'
down_revision = '0024_agent_policy'
branch_labels = None
depends_on = None


def upgrade():
    run_sql_file('catalogue_management_schema.sql')


def downgrade():
    op.drop_table('catalogue_change')
    for column in ('revision', 'source_url', 'updated_by'):
        op.drop_column('admission_campaign', column)
    for table in ('program', 'admission_requirement', 'tariff', 'fee_rule'):
        op.drop_constraint(table + '_validity_check', table)
        for column in ('publication_status', 'valid_from', 'valid_until', 'revision', 'updated_by'):
            op.drop_column(table, column)
    op.execute('DROP FUNCTION catalogue_visible(text, date, date)')
