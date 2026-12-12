from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
import psycopg
import pytest

from test_role_simplification import db, pytestmark as local_only  # noqa: F401


def test_study_plan_revision_generates_additive_sql_without_connecting(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "0016_grounded_message_metadata:0017_study_plans", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE program_study_plan" in sql
    assert "CREATE TABLE program_subject" in sql
    assert "program_study_plan_one_verified_idx" in sql
    assert "0017_study_plans" in sql
    for statement in ("DROP TABLE", "UPDATE program ", "INSERT INTO program_subject"):
        assert statement not in sql


@local_only
def test_study_plan_upgrade_constrains_plans_and_subjects(db):
    conn, upgrade = db
    upgrade("0017_study_plans")
    institution = conn.execute("INSERT INTO institution (code, name) VALUES ('IIT', 'IIT') RETURNING id").fetchone()[0]
    program = conn.execute(
        "INSERT INTO program (institution_id, code, name, level) VALUES (%s, 'IIT-ING-GI', 'GI', 'ingenieur') RETURNING id",
        (institution,),
    ).fetchone()[0]
    plan_sql = """INSERT INTO program_study_plan (program_id, title, status, source_file, source_sha256, verified_at)
                  VALUES (%s, 'Plan', %s, 'plan.pdf', %s, %s) RETURNING id"""
    plan = conn.execute(plan_sql, (program, "verified", "a" * 64, "2026-12-12")).fetchone()[0]
    subject_sql = """INSERT INTO program_subject (study_plan_id, subject_key, position, year_level, semester, name,
                     credits, hours, source_page) VALUES (%s, %s, %s, 1, 1, 'Bases de données', %s, %s, 1)"""
    conn.execute(subject_sql, (plan, "S1-001", 1, None, None))
    assert conn.execute("SELECT credits, hours FROM program_subject").fetchone() == (None, None)

    with pytest.raises(psycopg.errors.UniqueViolation):  # one verified plan per program
        conn.execute(plan_sql, (program, "verified", "b" * 64, "2026-12-12"))
    with pytest.raises(psycopg.errors.CheckViolation):  # verified needs verified_at
        conn.execute(plan_sql, (program, "verified", "c" * 64, None))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(plan_sql, (program, "draft", "not-a-hash", None))
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute(subject_sql, (plan, "S1-001", 2, None, None))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(subject_sql, (plan, "S1-002", 2, -1, None))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "UPDATE program_study_plan SET academic_year = '2025/26' WHERE id = %s", (plan,))
    conn.execute("UPDATE program_study_plan SET academic_year = '2025-2026', credit_system = 'ects' WHERE id = %s",
                 (plan,))

    conn.execute("DELETE FROM program_study_plan WHERE id = %s", (plan,))
    assert conn.execute("SELECT count(*) FROM program_subject").fetchone() == (0,)
