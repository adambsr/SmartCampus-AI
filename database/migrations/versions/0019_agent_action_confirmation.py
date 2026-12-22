"""SA-63 durable, scoped agent action confirmations."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0019_agent_action_confirmation"
down_revision = "0018_equivalence_report"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("agent_action_confirmation_schema.sql")


def downgrade() -> None:
    op.execute("DROP TABLE agent_action_confirmation")
    op.execute("ALTER TABLE conversation_message DROP CONSTRAINT conversation_message_action_scope_key")
    op.execute("ALTER TABLE conversation DROP CONSTRAINT conversation_action_owner_key")
    op.execute("ALTER TABLE account_session DROP CONSTRAINT account_session_action_owner_key")
