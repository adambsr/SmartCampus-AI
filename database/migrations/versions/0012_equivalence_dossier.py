"""SA-70 private candidate equivalence dossiers."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0012_equivalence_dossier"
down_revision = "0011_document_management"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("equivalence_dossier_schema.sql")


def downgrade() -> None:
    op.execute("DROP TABLE equivalence_subject_source, equivalence_subject, equivalence_document, equivalence_request")
