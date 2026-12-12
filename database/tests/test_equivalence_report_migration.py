from io import StringIO
from pathlib import Path

import dotenv
import psycopg
import pytest
from alembic import command
from alembic.config import Config

from test_role_simplification import db, pytestmark as local_only  # noqa: F401


def test_report_revision_renders_offline_without_connecting(monkeypatch):
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "0017_study_plans:0018_equivalence_report", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE equivalence_report (" in sql
    assert "CREATE TABLE equivalence_report_decision (" in sql
    assert "DEFAULT 1 CHECK (target_year BETWEEN 1 AND 6)" in sql
    assert sql.count("EXECUTE FUNCTION prevent_equivalence_report_change()") == 2
    assert "DROP TABLE" not in sql


@local_only
def test_report_upgrade_preserves_confirmed_dossiers_and_enforces_immutability(db):
    conn, upgrade = db
    upgrade("0017_study_plans")
    conn.execute("INSERT INTO institution (code, name) VALUES ('IIT', 'IIT')")
    conn.execute("INSERT INTO program (institution_id, code, name, level) VALUES (1, 'TEST', 'Test', 'ingenieur')")
    conn.execute("INSERT INTO app_user (email, full_name, role) VALUES ('candidate@example.test', 'Candidate', 'candidate'), "
                 "('admin@example.test', 'Admin', 'admin')")
    conn.execute("""INSERT INTO equivalence_request (candidate_id, program_id, request_version, confirmed_version, confirmed_at)
                    VALUES (1, 1, 4, 4, now())""")
    before = conn.execute("SELECT request_version, confirmed_version, confirmed_at FROM equivalence_request").fetchone()
    upgrade("0018_equivalence_report")
    assert conn.execute("SELECT request_version, confirmed_version, confirmed_at, target_year, target_track "
                        "FROM equivalence_request").fetchone() == (*before, 1, None)
    conn.execute("""INSERT INTO equivalence_report
                    (request_id, request_version, generated_by, input_snapshot, comparison_snapshot, document_references)
                    VALUES (1, 4, 1, '{}', '{}', '[]')""")
    with pytest.raises(psycopg.IntegrityError):
        conn.execute("UPDATE equivalence_report SET input_snapshot = '{\"changed\": true}'")
    with pytest.raises(psycopg.IntegrityError):
        conn.execute("DELETE FROM equivalence_report")
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("""INSERT INTO equivalence_report_decision (report_id, reviewer_id, outcome, justification)
                        VALUES (1, 2, 'approved', E' \t')""")
    conn.execute("""INSERT INTO equivalence_report_decision (report_id, reviewer_id, outcome, justification)
                    VALUES (1, 2, 'approved', 'Vérifié')""")
    with pytest.raises(psycopg.IntegrityError):
        conn.execute("UPDATE equivalence_report_decision SET outcome = 'rejected'")
