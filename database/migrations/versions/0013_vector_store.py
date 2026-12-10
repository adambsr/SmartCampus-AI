"""SA-46 vector store: vector(1024) embeddings, cosine HNSW index, chunk document version."""

from alembic import op

from migrations.sql_file import run_sql_file

revision = "0013_vector_store"
down_revision = "0012_equivalence_dossier"
branch_labels = None
depends_on = None


def upgrade() -> None:
    run_sql_file("vector_store_schema.sql")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS document_chunk_embedding_hnsw_idx")
    op.execute("""
        ALTER TABLE document_chunk
            DROP CONSTRAINT IF EXISTS document_chunk_embedding_model_check,
            ALTER COLUMN embedding TYPE vector,
            DROP CONSTRAINT IF EXISTS document_chunk_document_version_chunk_key,
            DROP CONSTRAINT IF EXISTS document_chunk_document_version_check
    """)
    # Older versions' chunks would break the original (document_id, chunk_index) key.
    op.execute("""
        DELETE FROM document_chunk c USING source_document d
        WHERE d.id = c.document_id AND c.document_version <> d.version
    """)
    op.execute("ALTER TABLE document_chunk DROP COLUMN IF EXISTS document_version")
    op.execute("ALTER TABLE document_chunk ADD CONSTRAINT document_chunk_document_id_chunk_index_key"
               " UNIQUE (document_id, chunk_index)")
