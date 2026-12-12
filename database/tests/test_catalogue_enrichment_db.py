"""Opt-in real PostgreSQL tests; never read DATABASE_URL, TEST_DATABASE_URL or dotenv.

Only enable after separate approval for the disposable loopback target. The
fixture installs historical catalogue SQL in a random schema, not a Neon branch.
It creates a revision marker for the snapshot fixture, not a migrated application.
"""
from datetime import datetime, timedelta, timezone
import importlib.util
import os
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("catalogue_db_importer", ROOT / "database/scripts/enrich_catalogue.py")
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)
pytestmark = pytest.mark.skipif(os.environ.get("SMARTCAMPUS_RUN_LOCAL_CATALOGUE_TESTS") != "1",
                               reason="Requires explicit approval and disposable local catalogue test opt-in")
TARGET = "a" * 64


def approval(loaded, snapshot):
    report = enrich.build_report(loaded, snapshot, "dry_run", TARGET)
    now = datetime.now(timezone.utc)
    return {**{k: report[k] for k in ("plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256")},
            "approved_by": "Synthetic local test reviewer", "approval_reference": "disposable-test-only",
            "approved_at": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(), "authorize_reads": True, "authorize_writes": True}


@pytest.fixture
def local_catalogue(monkeypatch):
    params = conninfo_to_dict(os.environ.get("SMARTCAMPUS_LOCAL_CATALOGUE_TEST_URL", ""))
    if (params.get("host") not in {"127.0.0.1", "::1"} or not params.get("port")
            or not params.get("dbname") or not params.get("user")
            or params["dbname"].lower() in {"neondb", "smartcampus-test", "smartcampus_test"}
            or {"hostaddr", "service", "servicefile", "options", "passfile"} & params.keys()):
        pytest.fail("An explicit approved disposable loopback database with port and user is required")
    for key in list(os.environ):
        if key.startswith("PG"):
            monkeypatch.delenv(key)
    schema = "catalogue_test_" + uuid4().hex
    monkeypatch.setattr(enrich, "CATALOGUE_SCHEMA", schema)
    loaded = enrich.load_dataset()
    with psycopg.connect(**params, autocommit=True, row_factory=dict_row, connect_timeout=5) as control:
        control.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            options = f"-csearch_path={schema} -cstatement_timeout=10000"
            with psycopg.connect(**params, autocommit=True, row_factory=dict_row, options=options) as conn:
                source = (ROOT / "database/schema/catalog_schema.sql").read_text(encoding="utf-8")
                conn.execute("\n".join(line for line in source.splitlines() if line.strip().upper() not in {"BEGIN;", "COMMIT;"}))
                conn.execute("CREATE TABLE alembic_version (version_num text PRIMARY KEY)")
                conn.execute("INSERT INTO alembic_version VALUES (%s)", (loaded["baseline"]["alembic_revisions"][0],))
                aliases = {"institution_code", "program_code", "from_code", "to_code"}
                for key, table in enrich.TABLES.items():
                    for row in loaded["baseline"][key]:
                        columns = [k for k in row if k not in aliases]
                        statement = sql.SQL("INSERT INTO {} ({}) OVERRIDING SYSTEM VALUE VALUES ({})").format(
                            sql.Identifier(table), sql.SQL(",").join(map(sql.Identifier, columns)),
                            sql.SQL(",").join(sql.Placeholder() for _ in columns))
                        conn.execute(statement, tuple(row[k] for k in columns))
                conn.execute("""CREATE TABLE preserved_business_reference (
                    kind text PRIMARY KEY, program_id bigint NOT NULL REFERENCES program(id))""")
                for kind in ("application", "recommendation", "equivalence_request"):
                    conn.execute("INSERT INTO preserved_business_reference VALUES (%s, 2)", (kind,))
                assert enrich.read_snapshot(conn) == loaded["baseline"]
                yield conn, loaded, params, options
        finally:
            control.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def test_real_import_idempotence_and_foreign_keys(local_catalogue):
    conn, loaded, _, _ = local_catalogue
    schema = conn.execute("SELECT current_schema() AS name").fetchone()["name"]
    before = enrich.read_snapshot(conn)
    settings_checked = []

    def check_transaction_settings(report):
        if report["outcome"] == "review_ready":
            settings = conn.execute("""SELECT current_schema() AS name,
                current_setting('transaction_read_only') AS read_only""").fetchone()
            assert settings == {"name": schema, "read_only": "on" if report["mode"] == "dry_run" else "off"}
            settings_checked.append(report["mode"])

    def set_session_schema(name):
        conn.execute("SELECT set_config('search_path', %s, false)", (name,))

    # No startup-option dependency: the importer must override this wrong schema
    # within its transaction and restore the caller's session after it finishes.
    set_session_schema("pg_catalog")
    dry = enrich.run_database(conn, loaded, dry_run=True, target_sha256=TARGET, emit=check_transaction_settings)
    assert conn.execute("SHOW search_path").fetchone()["search_path"] == "pg_catalog"
    set_session_schema(schema)
    assert dry["outcome"] == "dry_run" and enrich.read_snapshot(conn) == before
    set_session_schema("pg_catalog")
    result = enrich.run_database(conn, loaded, dry_run=False, target_sha256=TARGET,
                                 approval=approval(loaded, before), emit=check_transaction_settings)
    assert conn.execute("SHOW search_path").fetchone()["search_path"] == "pg_catalog"
    set_session_schema(schema)
    assert result["outcome"] == "committed" and result["updated_programmes"] == 22, result
    after = enrich.read_snapshot(conn)
    descriptive_changes = 0
    changed_timestamps = 0
    for old, new in zip(before["programs"], after["programs"], strict=True):
        assert {k: v for k, v in old.items() if k not in enrich.FIELDS | {"updated_at"}} == {
            k: v for k, v in new.items() if k not in enrich.FIELDS | {"updated_at"}}
        descriptive_changes += sum(old[field] != new[field] for field in enrich.FIELDS)
        changed_timestamps += old["updated_at"] != new["updated_at"]
    assert descriptive_changes == 64 and changed_timestamps == 22
    for key in enrich.TABLES:
        if key != "programs":
            assert after[key] == before[key]
    assert {r["program_id"] for r in conn.execute("SELECT program_id FROM preserved_business_reference")} == {2}
    set_session_schema("pg_catalog")
    again = enrich.run_database(conn, loaded, dry_run=False, target_sha256=TARGET,
                                approval=approval(loaded, after), emit=check_transaction_settings)
    assert conn.execute("SHOW search_path").fetchone()["search_path"] == "pg_catalog"
    set_session_schema(schema)
    assert again["outcome"] == "committed" and again["updated_programmes"] == 0
    assert enrich.read_snapshot(conn) == after
    assert settings_checked == ["dry_run", "apply", "apply"]


def test_real_middle_failure_rolls_back(local_catalogue):
    conn, loaded, _, _ = local_catalogue
    conn.execute("""CREATE FUNCTION reject_catalogue_update() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN IF NEW.id=8 THEN RAISE EXCEPTION 'synthetic update failure'; END IF; RETURN NEW; END $$""")
    conn.execute("CREATE TRIGGER reject_update BEFORE UPDATE ON program FOR EACH ROW EXECUTE FUNCTION reject_catalogue_update()")
    result = enrich.run_database(conn, loaded, dry_run=False, target_sha256=TARGET,
                                 approval=approval(loaded, loaded["baseline"]))
    assert result["outcome"] == "rolled_back", result
    assert enrich.read_snapshot(conn) == loaded["baseline"]


@pytest.mark.parametrize("mutation", [
    "UPDATE program SET description='newer verified value', updated_at=now() WHERE id=1",
    "UPDATE program SET updated_at=now() WHERE id=1",
    "UPDATE admission_campaign SET status='closed' WHERE id=1",
    "UPDATE alembic_version SET version_num='0017_unreviewed'",
    "DELETE FROM admission_requirement WHERE program_id=19; DELETE FROM program WHERE id=19",
])
def test_real_drift_blocks_all_import_writes(local_catalogue, mutation):
    conn, loaded, _, _ = local_catalogue
    authorized = approval(loaded, loaded["baseline"])
    conn.execute(mutation)
    before = enrich.read_snapshot(conn)
    result = enrich.run_database(conn, loaded, dry_run=False, target_sha256=TARGET, approval=authorized)
    assert result["outcome"] == "blocked" and result["conflicts"]
    assert enrich.read_snapshot(conn) == before


def test_real_normalized_duplicate_is_blocked(local_catalogue):
    conn, loaded, _, _ = local_catalogue
    conn.execute("""INSERT INTO accepted_background (id,requirement_id,kind,value) OVERRIDING SYSTEM VALUE
        SELECT 999,requirement_id,kind,upper(value) || ' ' FROM accepted_background WHERE id=1""")
    result = enrich.run_database(conn, loaded, dry_run=True, target_sha256=TARGET)
    assert result["outcome"] == "blocked" and "Duplicate natural key" in result["error"]


def test_concurrent_catalogue_writer_cannot_change_locked_snapshot(local_catalogue):
    conn, loaded, params, options = local_catalogue
    attempted = []
    def attempt_writer(report):
        if report["outcome"] == "prepared" and "approval" in report:
            with psycopg.connect(**params, autocommit=True, options=options) as other:
                other.execute("SET lock_timeout='100ms'")
                with pytest.raises(psycopg.errors.LockNotAvailable):
                    other.execute("UPDATE program SET credits=180 WHERE id=1")
                attempted.append(True)
    result = enrich.run_database(conn, loaded, dry_run=False, target_sha256=TARGET,
                                 approval=approval(loaded, loaded["baseline"]), emit=attempt_writer)
    assert result["outcome"] == "committed" and attempted == [True], result
