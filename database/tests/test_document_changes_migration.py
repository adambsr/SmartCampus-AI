"""SA-48: 0014_document_changes starts the history of existing documents and logs new changes."""
from test_role_simplification import db, pytestmark  # noqa: F401


def test_sa48_upgrade_seeds_history_and_installs_the_trigger(db):
    conn, upgrade = db
    upgrade("0013_vector_store")
    conn.execute("INSERT INTO institution(code, name) VALUES ('IIT', 'IIT')")
    conn.execute("""INSERT INTO source_document (external_id, institution_id, title, document_type, format,
                                                 version, publication_status, published_at)
                    VALUES ('iit-1', 1, 'Frais', 'tuition_fees', 'pdf', 2, 'published', now())""")
    upgrade("0014_document_changes")

    assert conn.execute("SELECT document_id, change_type::text, document_version FROM document_change"
                        ).fetchall() == [(1, "created", 2)]
    conn.execute("UPDATE source_document SET last_synced_at = now() WHERE id = 1")
    conn.execute("UPDATE source_document SET version = 3, checksum = repeat('a', 64) WHERE id = 1")
    conn.execute("DELETE FROM source_document WHERE id = 1")
    assert conn.execute("SELECT change_type::text, previous_version, document_version, changed_fields"
                        " FROM document_change ORDER BY id").fetchall() == [
        ("created", None, 2, []),
        ("new_version", 2, 3, ["checksum", "version"]),
        ("deleted", 3, 3, []),
    ]
