import psycopg
import pytest

from test_role_simplification import db, pytestmark


def test_sa70_upgrade_preserves_existing_records_and_enforces_dossier_provenance(db):
    conn, upgrade = db
    upgrade("0011_document_management")
    conn.execute("INSERT INTO app_user(email, full_name) VALUES ('existing@example.com', 'Existing Candidate')")
    conn.execute("INSERT INTO institution(code, name) VALUES ('IIT', 'IIT')")
    conn.execute("INSERT INTO program(institution_id, code, name, level) VALUES (1, 'ENG', 'Engineering', 'ingenieur')")
    conn.execute("INSERT INTO application(user_id, program_id) VALUES (1, 1)")
    upgrade("0012_equivalence_dossier")
    assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0012_equivalence_dossier"
    assert conn.execute("SELECT email FROM app_user").fetchone()[0] == "existing@example.com"
    assert conn.execute("SELECT user_id, program_id FROM application").fetchone() == (1, 1)
    assert conn.execute("SELECT count(*) FROM equivalence_request").fetchone() == (0,)
    conn.execute("INSERT INTO equivalence_request(candidate_id, program_id) VALUES (1, 1), (1, 1)")
    conn.execute("INSERT INTO equivalence_subject(request_id, attributes, origin) VALUES (1, '{}', 'manual')")
    conn.execute("""INSERT INTO equivalence_document
                     (request_id, document_type, storage_key, original_name, format, mime_type, size_bytes, sha256)
                    VALUES (2, 'transcript', '1/v1.pdf', 'notes.pdf', 'pdf', 'application/pdf', 1, 'test')""")
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conn.execute("INSERT INTO equivalence_subject_source(request_id, subject_id, document_id) VALUES (1, 1, 1)")
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE equivalence_request SET confirmed_version = 2, confirmed_at = now() WHERE id = 1")
