"""SA-49: 0015_document_indexing queues existing published documents and new changes."""
from test_role_simplification import db, pytestmark  # noqa: F401


def test_sa49_upgrade_queues_published_documents_and_new_changes(db):
    conn, upgrade = db
    upgrade("0014_document_changes")
    conn.execute("INSERT INTO institution(code, name) VALUES ('IIT', 'IIT')")
    conn.execute("""INSERT INTO source_document (external_id, institution_id, title, document_type, format,
                                                 publication_status, published_at)
                    VALUES ('pub', 1, 'Publié', 'tuition_fees', 'html', 'published', now()),
                           ('draft', 1, 'Brouillon', 'tuition_fees', 'html', 'draft', NULL)""")
    upgrade("0015_document_indexing")

    assert conn.execute("SELECT document_id, action, status::text FROM document_index_job").fetchall() == [
        (1, "index", "pending")]
    conn.execute("UPDATE source_document SET title = 'Nouveau titre' WHERE id = 1")  # no reindex needed
    conn.execute("UPDATE source_document SET content = '# Frais' WHERE id = 1")
    conn.execute("UPDATE source_document SET publication_status = 'withdrawn', withdrawn_at = now() WHERE id = 1")
    conn.execute("UPDATE source_document SET title = 'Toujours brouillon' WHERE id = 2")
    conn.execute("DELETE FROM source_document WHERE id = 2")
    assert conn.execute("SELECT document_id, action FROM document_index_job ORDER BY id").fetchall() == [
        (1, "index"), (1, "index"), (1, "remove"), (2, "remove")]
