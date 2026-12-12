"""Offline catalogue safety tests. No app settings, dotenv or database access."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "database/scripts/enrich_catalogue.py"
spec = importlib.util.spec_from_file_location("catalogue_enrichment", SCRIPT)
enrich = importlib.util.module_from_spec(spec)
spec.loader.exec_module(enrich)


@pytest.fixture
def loaded():
    return enrich.load_dataset()


@pytest.fixture
def package(tmp_path):
    shutil.copytree(enrich.DEFAULT_DATASET.parent, tmp_path / "package")
    return tmp_path / "package" / enrich.DEFAULT_DATASET.name


def rewrite(path, modify):
    data = json.loads(path.read_text(encoding="utf-8"))
    modify(data)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def approval_for(loaded, observed, target="a" * 64):
    report = enrich.build_report(loaded, observed, "dry_run", target)
    now = datetime.now(timezone.utc)
    return {**{k: report[k] for k in ("plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256")},
            "approved_by": "Synthetic test reviewer", "approval_reference": "offline-fixture-only",
            "approved_at": (now - timedelta(minutes=1)).isoformat(),
            "expires_at": (now + timedelta(hours=1)).isoformat(),
            "authorize_reads": True, "authorize_writes": True}


class Cursor:
    def __init__(self, rows):
        self.rows = deepcopy(rows)

    def fetchall(self):
        return self.rows


class FakeConnection:
    """Transaction state machine; real SQL/locking is separately covered by opt-in tests."""
    def __init__(self, snapshot, *, fail_update=None, fail_commit=False, wrong_row_count=False):
        self.snapshot = deepcopy(snapshot)
        self.fail_update = fail_update
        self.fail_commit = fail_commit
        self.wrong_row_count = wrong_row_count
        self.calls = []
        self.updates = 0

    @contextmanager
    def transaction(self):
        before = deepcopy(self.snapshot)
        try:
            yield
        except Exception:
            self.snapshot = before
            raise
        if self.fail_commit:
            raise ConnectionError("synthetic connection loss during commit")

    def execute(self, query, params=None):
        self.calls.append((query, deepcopy(params)))
        for table, statement in enrich.SNAPSHOT_SQL.items():
            if query == statement:
                return Cursor([{"record": r} for r in self.snapshot[table]])
        if query.startswith("SELECT version_num"):
            return Cursor([{"version_num": r} for r in self.snapshot["alembic_revisions"]])
        if query == "SELECT set_config('search_path', %s, true)":
            assert params == ("public",)
            return Cursor([{"set_config": "public"}])
        if query.startswith("SELECT id FROM program"):
            assert query.endswith("ORDER BY id FOR UPDATE")
            return Cursor([{"id": r["id"]} for r in self.snapshot["programs"] if r["id"] in params[0]])
        if query == enrich.UPDATE_SQL:
            self.updates += 1
            if self.updates == self.fail_update:
                raise RuntimeError("synthetic middle-of-import failure")
            row = next(r for r in self.snapshot["programs"] if r["id"] == params[4])
            assert (row["code"], row["institution_id"], row["updated_at"]) == params[5:8]
            assert [row[k] for k in ("description", "key_modules", "career_outcomes", "source_url")] == list(params[8:])
            for field, value in zip(("description", "key_modules", "career_outcomes", "source_url"), params[:4]):
                row[field] = deepcopy(value)
            row["updated_at"] = "2026-12-13T00:00:00+00:00"
            return Cursor([] if self.wrong_row_count else [{"id": row["id"]}])
        assert query.startswith(("SET TRANSACTION", "SET LOCAL", "LOCK TABLE")), query
        return Cursor([])


def test_reviewed_inventory_and_literal_values(loaded):
    assert loaded["counts"] == dict(programmes=31, changed_programmes=22, changed_fields=64,
                                    descriptions=22, module_arrays=21, outcome_arrays=13,
                                    source_urls=8, held_programmes=9)
    assert loaded["baseline"]["alembic_revisions"] == ["0016_grounded_message_metadata"]
    first = loaded["data"]["changes"][0]
    assert first["program_code"] == "IIT-PREPA" and first["expected_id"] == 1
    assert first["fields"]["key_modules"]["after"] == ["Analyse", "algèbre", "physique", "chimie", "informatique", "langues"]
    assert "relevées" in loaded["data"]["caveat"]
    for change in loaded["data"]["changes"]:
        assert change["fields"]["description"]["after"].endswith(loaded["data"]["caveat"])
        assert set(change["fields"]) <= enrich.FIELDS


def test_empty_source_arrays_preserve_nulls(loaded):
    prepa = loaded["data"]["changes"][0]
    assert "career_outcomes" not in prepa["fields"]
    finance = next(c for c in loaded["data"]["changes"] if c["program_code"] == "ISB-MP-FEIF")
    assert set(finance["fields"]) == {"description", "source_url"}


@pytest.mark.parametrize("mutation", [
    lambda d: d.update(unknown=True),
    lambda d: d["changes"].append(deepcopy(d["changes"][0])),
    lambda d: d["changes"][0].update(expected_id=999),
    lambda d: d["changes"][0].update(institution_code="ISB"),
    lambda d: d["changes"][0]["fields"].update(credits={"before": None, "after": 180}),
    lambda d: d["changes"][0]["fields"]["description"].update(after="invented"),
    lambda d: d["changes"][0]["fields"]["description"].update(before="newer database value"),
    lambda d: d["changes"][0]["fields"]["description"]["evidence"].update(classification="confirmed"),
    lambda d: d["changes"][0]["fields"]["description"]["evidence"].update(passage_ids=["SC-V3-002"]),
    lambda d: d["sources"]["neon"].update(path="../outside.json"),
    lambda d: d["sources"]["neon"].update(sha256="0" * 64),
    lambda d: d["expected"].update(changed_fields=999),
    lambda d: d["review_only"]["held_programmes"].pop(),
])
def test_invalid_packages_are_refused(package, mutation):
    rewrite(package, mutation)
    with pytest.raises(enrich.CatalogueError):
        enrich.load_dataset(package)


def test_source_bytes_are_fingerprinted(package):
    manifest = json.loads(package.read_text(encoding="utf-8"))
    source = package.parent / manifest["sources"]["fees"]["path"]
    source.write_bytes(source.read_bytes() + b" ")
    with pytest.raises(enrich.CatalogueError, match="fingerprint mismatch"):
        enrich.load_dataset(package)


@pytest.mark.parametrize("text", ['{"a": 1, "a": 2}', '{"a": NaN}', '{"a": Infinity}'])
def test_ambiguous_json_is_refused(text):
    with pytest.raises(enrich.CatalogueError):
        enrich.decode_json(text)


def test_baseline_diff_contains_only_reviewed_programmes(loaded):
    report = enrich.compare(loaded, loaded["baseline"])
    assert not report["conflicts"]
    assert len(report["pending"]) == 22
    assert not report["already_desired"]


@pytest.mark.parametrize(("table", "field", "value"), [
    ("programs", "description", "More recent verified description"),
    ("programs", "updated_at", "2026-12-13T00:00:00+00:00"),
    ("programs", "name", "Different name"),
    ("programs", "credits", 180),
    ("admission_requirements", "required_documents", ["New requirement"]),
    ("accepted_backgrounds", "value", "New speciality"),
    ("tariffs", "amount", 999),
    ("fee_rules", "rule", "Changed rule"),
    ("pathways", "condition", "New condition"),
    ("campaigns_review_only", "status", "closed"),
    ("institutions", "name", "New institution name"),
])
def test_any_unreviewed_catalogue_drift_blocks_apply(loaded, table, field, value):
    observed = deepcopy(loaded["baseline"])
    observed[table][0][field] = value
    assert enrich.compare(loaded, observed)["conflicts"]


@pytest.mark.parametrize("change_kind", ["missing", "added", "new_revision", "partial"])
def test_missing_added_revision_and_partial_states(loaded, change_kind):
    observed = deepcopy(loaded["baseline"])
    if change_kind == "missing":
        observed["programs"] = [p for p in observed["programs"] if p["code"] != "IIT-ARCH"]
        observed["admission_requirements"] = [a for a in observed["admission_requirements"] if a["program_code"] != "IIT-ARCH"]
    elif change_kind == "added":
        row = deepcopy(observed["programs"][0]); row.update(id=999, code="IIT-NEW")
        observed["programs"].append(row)
    elif change_kind == "new_revision":
        observed["alembic_revisions"] = ["0017_unreviewed"]
    else:
        observed["programs"][0]["description"] = loaded["data"]["changes"][0]["fields"]["description"]["after"]
    assert enrich.compare(loaded, observed)["conflicts"]


def test_normalized_duplicates_are_refused(loaded):
    observed = deepcopy(loaded["baseline"])
    row = deepcopy(observed["accepted_backgrounds"][0]); row.update(id=999, value=" " + row["value"].upper() + " ")
    observed["accepted_backgrounds"].append(row)
    with pytest.raises(enrich.CatalogueError, match="Duplicate natural key"):
        enrich.compare(loaded, observed)


def test_dry_run_is_read_only_and_has_field_level_diff(loaded):
    db = FakeConnection(loaded["baseline"])
    report = enrich.run_database(db, loaded, dry_run=True, target_sha256="a" * 64)
    assert report["outcome"] == "dry_run" and db.updates == 0
    assert db.snapshot == loaded["baseline"]
    assert "READ ONLY" in db.calls[0][0]
    assert db.calls[1] == ("SELECT set_config('search_path', %s, true)", ("public",))
    assert not any(q.startswith("LOCK") for q, _ in db.calls)
    assert sum(len(c["fields"]) for c in report["pending"]) == 64


def test_apply_preserves_ids_protected_tables_and_second_run_timestamps(loaded):
    db = FakeConnection(loaded["baseline"])
    first = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                approval=approval_for(loaded, db.snapshot))
    assert first["outcome"] == "committed" and first["updated_programmes"] == 22
    assert db.updates == 22
    for table in enrich.TABLES:
        if table != "programs":
            assert db.snapshot[table] == loaded["baseline"][table]
    after = deepcopy(db.snapshot)
    for before, current in zip(loaded["baseline"]["programs"], after["programs"]):
        for key in set(before) - enrich.FIELDS - {"updated_at"}:
            assert current[key] == before[key]
    second = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                 approval=approval_for(loaded, db.snapshot))
    assert second["outcome"] == "committed" and second["updated_programmes"] == 0
    assert db.snapshot == after and db.updates == 22


@pytest.mark.parametrize("options", [{"fail_update": 8}, {"wrong_row_count": True}])
def test_partial_failures_roll_back_entire_transaction(loaded, options):
    db = FakeConnection(loaded["baseline"], **options)
    report = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                 approval=approval_for(loaded, db.snapshot))
    assert report["outcome"] in {"rolled_back", "blocked"}
    assert db.snapshot == loaded["baseline"]


def test_commit_connection_loss_is_never_reported_as_rollback(loaded):
    db = FakeConnection(loaded["baseline"], fail_commit=True)
    report = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                 approval=approval_for(loaded, db.snapshot))
    assert report["outcome"] == "unknown_commit_outcome"


def test_audit_failure_before_updates_prevents_writes(loaded):
    db = FakeConnection(loaded["baseline"])
    def unavailable(_):
        raise OSError("synthetic unavailable audit storage")
    report = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                 approval=approval_for(loaded, db.snapshot), emit=unavailable)
    assert report["outcome"] == "rolled_back" and db.updates == 0


def test_final_audit_failure_reports_committed_data(loaded):
    db = FakeConnection(loaded["baseline"])
    def unavailable_after_commit(report):
        if report["outcome"] == "committed":
            raise OSError("synthetic final publication failure")
    report = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64,
                                 approval=approval_for(loaded, db.snapshot), emit=unavailable_after_commit)
    assert report["outcome"] == "committed_audit_failed" and db.updates == 22


@pytest.mark.parametrize("field", ["plan_sha256", "dataset_sha256", "observed_snapshot_sha256", "target_sha256",
                                   "authorize_reads", "authorize_writes", "expires_at"])
def test_approval_must_match_current_plan_and_time(loaded, field):
    db = FakeConnection(loaded["baseline"])
    approval = approval_for(loaded, db.snapshot)
    approval[field] = (False if field.startswith("authorize") else "2000-01-01T00:00:00+00:00"
                       if field == "expires_at" else "0" * 64)
    report = enrich.run_database(db, loaded, dry_run=False, target_sha256="a" * 64, approval=approval)
    assert report["outcome"] == "blocked" and db.updates == 0


def test_newer_timestamp_on_desired_row_is_no_op_but_protected_change_is_conflict(loaded):
    observed = deepcopy(loaded["baseline"])
    change = loaded["data"]["changes"][0]
    observed["programs"][0] = enrich.desired_program(observed["programs"][0], change)
    observed["programs"][0]["updated_at"] = "2027-01-01T00:00:00+00:00"
    assert "IIT-PREPA" in enrich.compare(loaded, observed)["already_desired"]
    observed["programs"][0]["teaching_language"] = "en"
    assert enrich.compare(loaded, observed)["conflicts"]


def test_update_values_never_enter_sql(loaded):
    change = deepcopy(loaded["data"]["changes"][0])
    payload = "'); DELETE FROM program; --"
    change["fields"]["description"]["after"] = payload
    params = enrich.update_parameters(loaded["baseline"]["programs"][0], change)
    assert payload in params and payload not in enrich.UPDATE_SQL
    assert enrich.UPDATE_SQL.count("%s") == len(params)


def test_plan_digest_is_deterministic_and_binds_target_and_baseline(loaded):
    first = enrich.build_report(loaded, loaded["baseline"], "dry_run", "a" * 64)
    second = enrich.build_report(loaded, loaded["baseline"], "apply", "a" * 64)
    assert first["plan_sha256"] == second["plan_sha256"]
    assert first["plan_sha256"] != enrich.build_report(loaded, loaded["baseline"], "dry_run", "b" * 64)["plan_sha256"]


def test_audit_files_are_readable_and_never_overwrite_existing_reports(loaded, tmp_path):
    report = enrich.build_report(loaded, loaded["baseline"], "offline")
    stem = tmp_path / "review"
    audit = enrich.AuditFiles(stem); audit.write(report)
    assert json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))["plan_sha256"] == report["plan_sha256"]
    assert "IIT-PREPA" in stem.with_suffix(".md").read_text(encoding="utf-8")
    with pytest.raises(enrich.CatalogueError, match="already exists"):
        enrich.AuditFiles(stem)


def test_offline_cli_ignores_credentials_and_never_imports_psycopg(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DATABASE_URL", "postgresql://sensitive:secret@should-never-connect/neondb")
    monkeypatch.setenv("PGHOST", "should-never-connect")
    monkeypatch.setitem(sys.modules, "psycopg", None)
    monkeypatch.chdir(tmp_path)
    assert enrich.main(["--offline-check"]) == 0
    output = capsys.readouterr().out
    assert "offline_validated" in output and "secret" not in output


@pytest.mark.parametrize("arguments", [["--dry-run"], ["--dry-run", "--report", "unused"],
                                       ["--apply", "--report", "unused"]])
def test_database_cli_refuses_missing_authorization_before_import(monkeypatch, tmp_path, arguments):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(sys.modules, "psycopg", None)
    assert enrich.main(arguments) == 2
    assert not list(tmp_path.iterdir())


def test_offline_subprocess_runs_from_any_directory_without_app_config(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in {"DATABASE_URL", "TEST_DATABASE_URL"}}
    result = subprocess.run([sys.executable, str(SCRIPT), "--offline-check"], cwd=tmp_path,
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["outcome"] == "offline_validated"


@pytest.fixture
def clean_connection_environment(monkeypatch):
    for key in list(os.environ):
        if key.startswith("PG"):
            monkeypatch.delenv(key)


@pytest.mark.parametrize("url", [
    "", "postgresql://user:synthetic@127.0.0.1/local",
    "postgresql://user:synthetic@unapproved.example/neondb",
    "postgresql://user:synthetic@ep-example.neon.tech/smartcampus-test",
    "postgresql://user:synthetic@ep-example.neon.tech/smartcampus_test",
    "host=ep-example.neon.tech dbname=neondb",
    "host=ep-example.neon.tech user=user dbname=neondb hostaddr=127.0.0.1",
    "host=ep-example.neon.tech user=user dbname=neondb options=-csearch_path=other",
    "host=ep-example.neon.tech user=user dbname=neondb service=unapproved",
    "host=ep-example.neon.tech,other.neon.tech user=user dbname=neondb",
])
def test_indirect_or_unapproved_database_targets_are_refused(clean_connection_environment, url):
    with pytest.raises(enrich.CatalogueError):
        enrich.connection_parameters(url)


def test_connection_parameters_bind_target_and_pin_public_schema(clean_connection_environment, monkeypatch):
    params, target = enrich.connection_parameters("postgresql://user:synthetic@ep-example.neon.tech/neondb?sslmode=require")
    assert params["autocommit"] is True and "options" not in params
    assert params["sslmode"] == "require" and len(target) == 64
    _, rotated = enrich.connection_parameters("postgresql://user:rotated@ep-example.neon.tech/neondb?sslmode=require")
    assert target == rotated  # Passwords are neither printed nor included in target fingerprints.
    monkeypatch.setenv("PGHOST", "unexpected-host")
    with pytest.raises(enrich.CatalogueError, match="PG"):
        enrich.connection_parameters("postgresql://user:synthetic@ep-example.neon.tech/neondb")


def test_connection_failures_are_audited_without_exposing_credentials(clean_connection_environment, monkeypatch, tmp_path, capsys):
    import psycopg
    secret = "synthetic-secret-must-never-be-logged"
    monkeypatch.setenv("DATABASE_URL", f"postgresql://user:{secret}@ep-example.neon.tech/neondb")
    def unavailable(**kwargs):
        raise RuntimeError("synthetic driver failure containing " + secret)
    monkeypatch.setattr(psycopg, "connect", unavailable)
    stem = tmp_path / "connection-failure"
    assert enrich.main(["--dry-run", "--authorize-database-read", "--report", str(stem)]) == 2
    output = capsys.readouterr()
    assert secret not in output.out + output.err
    for suffix in (".json", ".md"):
        assert secret not in stem.with_suffix(suffix).read_text(encoding="utf-8")
    assert json.loads(stem.with_suffix(".json").read_text(encoding="utf-8"))["outcome"] == "blocked"
