"""SA-74 concurrency and migration checks on the opt-in disposable PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg
import pytest
from sqlalchemy.exc import DBAPIError

from test_role_simplification import db, pytestmark

REVISION = "0009_application_null_campaign"


def seed_catalog(conn):
    conn.execute("INSERT INTO institution(code, name) VALUES ('IIT', 'IIT')")
    conn.execute("INSERT INTO program(institution_id, code, name, level) VALUES (1, 'DEMO', 'Demo', 'licence')")
    conn.execute("INSERT INTO admission_campaign(institution_id, academic_year, status) VALUES (1, '2026-2027', 'open')")
    conn.execute("INSERT INTO app_user(email, full_name) VALUES ('candidate@example.com', 'Candidate')")


def test_duplicate_legacy_rows_abort_index_creation_without_data_loss(db):
    conn, upgrade = db
    upgrade("0008_simplify_roles")
    seed_catalog(conn)
    conn.execute("INSERT INTO application(user_id, program_id) VALUES (1, 1), (1, 1)")
    with pytest.raises(DBAPIError):
        upgrade(REVISION)
    assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0008_simplify_roles"
    assert conn.execute("SELECT count(*) FROM application").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM application_history").fetchone()[0] == 2


def test_application_keys_and_status_history_under_concurrent_writes(db):
    conn, upgrade = db
    upgrade(REVISION)
    seed_catalog(conn)
    schema = conn.execute("SELECT current_schema()").fetchone()[0]
    uri = os.environ["SMARTCAMPUS_LOCAL_MIGRATION_URL"]

    def race(statement, params):
        barrier = Barrier(2, timeout=10)

        def run():
            with psycopg.connect(uri, options=f"-csearch_path={schema},public -cstatement_timeout=10000") as worker:
                worker.execute("SELECT set_config('app.user_id', '1', true)")
                barrier.wait()
                return worker.execute(statement, params).fetchone()

        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(lambda _: run(), range(2)))

    ids = []
    for campaign in (None, 1):
        created = race(
            """INSERT INTO application(user_id, program_id, campaign_id) VALUES (1, 1, %s)
               ON CONFLICT DO NOTHING RETURNING id""", (campaign,),
        )
        (draft,) = [row[0] for row in created if row is not None]
        ids.append(draft)
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE application SET status = 'submitted' WHERE id = %s", (draft,))

    with pytest.raises(psycopg.errors.UniqueViolation):
        with conn.transaction():
            conn.execute("UPDATE app_user SET full_name = 'Updated' WHERE id = 1")
            conn.execute("UPDATE application SET campaign_id = NULL WHERE id = %s", (ids[1],))
    assert conn.execute("SELECT full_name FROM app_user WHERE id = 1").fetchone()[0] == "Candidate"

    submitted = race(
        """UPDATE application SET status = 'submitted', consent_at = statement_timestamp(),
                  submitted_at = statement_timestamp()
           WHERE id = %s AND status = 'draft' RETURNING submitted_at""", (ids[0],),
    )
    (timestamp,) = [row[0] for row in submitted if row is not None]
    assert conn.execute("SELECT consent_at, submitted_at FROM application WHERE id = %s", (ids[0],)).fetchone() == (
        timestamp, timestamp,
    )
    assert conn.execute(
        """SELECT from_status::text, to_status::text, changed_by FROM application_history
           WHERE application_id = %s ORDER BY id""", (ids[0],),
    ).fetchall() == [(None, "draft", 1), ("draft", "submitted", 1)]
