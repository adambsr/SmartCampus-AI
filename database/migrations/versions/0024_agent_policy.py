"""SA-67 administrative restrictions on agent tools and official sources."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0024_agent_policy"
down_revision = "0023_interview_eval_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("agent_policy_schema.sql")


def downgrade() -> None:
    op.drop_column("source_document", "agent_retrieval_enabled")
    op.drop_table("agent_tool_policy")
