"""SA-46: 0013_vector_store keeps existing chunks usable and enforces vector(1024)."""
import psycopg
import pytest

from test_role_simplification import db, pytestmark  # noqa: F401


def vector(dims: int, first: float = 1.0) -> str:
    return "[" + ",".join([str(first)] + ["0"] * (dims - 1)) + "]"


def test_sa46_upgrade_keeps_chunks_and_fixes_the_vector_size(db):
    conn, upgrade = db
    upgrade("0012_equivalence_dossier")
    conn.execute("INSERT INTO institution(code, name) VALUES ('IIT', 'IIT')")
    conn.execute("""INSERT INTO source_document (external_id, institution_id, title, document_type, format,
                                                 version, publication_status, published_at)
                    VALUES ('iit-1', 1, 'Frais', 'tuition_fees', 'pdf', 3, 'published', now())""")
    conn.execute(f"""INSERT INTO document_chunk (document_id, chunk_index, content, embedding, embedding_model)
                     VALUES (1, 0, 'ok', '{vector(1024)}', 'qwen3-embedding:0.6b'),
                            (1, 1, 'old model', '{vector(768)}', 'old-768'),
                            (1, 2, 'not embedded', NULL, NULL)""")
    upgrade("0013_vector_store")

    rows = conn.execute("SELECT chunk_index, document_version, embedding IS NOT NULL, embedding_model"
                        " FROM document_chunk ORDER BY chunk_index").fetchall()
    assert rows == [(0, 3, True, "qwen3-embedding:0.6b"), (1, 3, False, None), (2, 3, False, None)]
    assert conn.execute("SELECT indexdef FROM pg_indexes WHERE indexname = 'document_chunk_embedding_hnsw_idx'"
                        ).fetchone()[0].endswith("USING hnsw (embedding vector_cosine_ops)")
    with pytest.raises(psycopg.errors.DataException):
        conn.execute(f"UPDATE document_chunk SET embedding = '{vector(768)}', embedding_model = 'x'"
                     " WHERE chunk_index = 2")
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(f"UPDATE document_chunk SET embedding = '{vector(1024)}' WHERE chunk_index = 2")
    # Another version of the same document may reuse chunk indexes.
    conn.execute("INSERT INTO document_chunk (document_id, document_version, chunk_index, content)"
                 " VALUES (1, 4, 0, 'next version')")
