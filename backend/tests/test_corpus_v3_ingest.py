"""Safety checks for the controlled Corpus V3 operator script."""

import hashlib
import sys
from types import ModuleType, SimpleNamespace

import pytest

from scripts import ingest_corpus_v3 as ingest
from scripts import provision_and_ingest_corpus_v3 as provision
from scripts import corpus_target
from scripts.corpus_target import validate_target_url, verify_target
from scripts.ingest_corpus_v3 import existing_documents, plan_manifest, stage_file, verify_existing_manifest


TEST_URL = "postgresql://user:pass@ep-royal-cherry-bgk0edh9-pooler.c-9.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
PROD_URL = "postgresql://user:pass@ep-raspy-surf-bgffta7o-pooler.c-9.eu-central-1.aws.neon.tech/neondb?sslmode=require"


@pytest.fixture(autouse=True)
def no_pg_overrides(monkeypatch):
    for name in list(ingest.os.environ):
        if name.startswith("PG"):
            monkeypatch.delenv(name)


class _Connection:
    def execute(self, _sql):
        return self

    def fetchone(self):
        return {"name": "neondb", "revision": "0026_payment_schedules"}


class _Storage:
    def __init__(self, root):
        self.root = root

    def path(self, key):
        return self.root / key


def test_target_refuses_default_branch_and_wrong_database():
    with pytest.raises(ValueError, match="hostname"):
        verify_target(_Connection(), PROD_URL, "test")
    with pytest.raises(ValueError, match="database"):
        verify_target(_Connection(), "postgresql://user:pass@ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech/other", "test")
    verify_target(_Connection(), TEST_URL, "test")


@pytest.mark.parametrize("suffix", [
    "&host=elsewhere", "&hostaddr=127.0.0.1", "&dbname=other", "&port=6432",
    "&user=other", "&service=other", "&sslmode=disable", "&sslmode=require",
    "&channel_binding=disable", "#fragment",
])
def test_corpus_target_reuses_secure_libpq_validation(suffix):
    with pytest.raises((ValueError, ingest.psycopg.Error)):
        validate_target_url(TEST_URL + suffix, "test")


def test_inherited_pg_override_refused():
    ingest.os.environ["PGHOST"] = "elsewhere"
    try:
        with pytest.raises(ValueError, match="PG connection overrides"):
            validate_target_url(TEST_URL, "test")
    finally:
        del ingest.os.environ["PGHOST"]


def test_local_api_uses_verified_connection_before_login(monkeypatch):
    connection = _Connection()
    calls = []
    app = SimpleNamespace(dependency_overrides={})
    fake_main = ModuleType("app.main")
    fake_main.create_app = lambda: calls.append("app") or app
    monkeypatch.setitem(sys.modules, "app.main", fake_main)

    def settings():
        return SimpleNamespace(database_url=TEST_URL)

    settings.cache_clear = lambda: None
    monkeypatch.setattr(corpus_target, "get_settings", settings)

    class Client:
        def __init__(self, _app):
            calls.append("client")

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr(corpus_target, "TestClient", Client)
    with corpus_target.verified_api_client(connection, TEST_URL) as client:
        from app.db.session import get_db

        assert isinstance(client, Client)
        assert next(app.dependency_overrides[get_db]()) is connection
    assert calls == ["app", "client"]
    assert not app.dependency_overrides

    def wrong_settings():
        return SimpleNamespace(database_url=PROD_URL)

    wrong_settings.cache_clear = lambda: None
    monkeypatch.setattr(corpus_target, "get_settings", wrong_settings)
    with pytest.raises(ValueError, match="Local API settings"):
        with corpus_target.verified_api_client(connection, TEST_URL):
            pytest.fail("must not authenticate")
    assert calls == ["app", "client"]


@pytest.mark.parametrize("module,argv", [(ingest, ["ingest_corpus_v3"]), (provision, [])])
def test_invalid_url_refused_before_provision_or_ingestion_connection(monkeypatch, module, argv):
    unsafe = TEST_URL + "&hostaddr=127.0.0.1"
    monkeypatch.setenv("DATABASE_URL", unsafe)
    monkeypatch.setattr(module, "Settings", lambda: SimpleNamespace(database_url=unsafe))
    monkeypatch.setattr(module, "manifest", lambda: [])
    monkeypatch.setattr(module.psycopg, "connect", lambda *a, **k: pytest.fail("must not connect"))
    monkeypatch.setattr(sys, "argv", argv)
    with pytest.raises(ValueError):
        module.main()


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def execute(self, _sql):
        return self

    def fetchall(self):
        return self.rows


def test_null_checksum_legacy_documents_remain_distinct_for_review():
    original = [{"id": 1, "title": "legacy one", "checksum": None},
                {"id": 2, "title": "legacy two", "checksum": None},
                {"id": 40, "title": "current", "checksum": "a" * 64}]
    matched, legacy = existing_documents(_Rows(original))
    assert list(matched) == ["a" * 64]
    assert [row["id"] for row in legacy] == [1, 2]
    with pytest.raises(ValueError, match="Duplicate document checksum"):
        existing_documents(_Rows(original + [{"id": 41, "checksum": "a" * 64}]))


def test_existing_checksum_match_requires_complete_manifest_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(ingest, "FILES", tmp_path)
    (tmp_path / "example.docx").write_bytes(b"file bytes")
    digest = hashlib.sha256(b"file bytes").hexdigest()
    row = {"filename": "example.docx", "title": "Official title", "document_type": "regulation",
           "institution": "IIT", "program_code": "", "language": "fr", "academic_year": "",
           "source_url": "", "sha256": digest}
    record = {"id": 40, "checksum": digest, "title": "Official title", "document_type": "regulation",
              "institution": "IIT", "program_code": None, "language": "fr", "academic_year": None,
              "source_url": None, "format": "docx", "original_name": "example.docx",
              "file_sha256": digest, "mime_type": ingest.DOCX_MIME, "size_bytes": 10,
              "storage_key": "40/v1.docx", "version": 1}
    verify_existing_manifest(row, record)
    for field, value in (("title", "Different"), ("document_type", "career"),
                         ("institution", "ISB"), ("program_code", "OTHER"),
                         ("language", "en"), ("academic_year", "2026-2027"),
                         ("source_url", "https://example.test"), ("format", "pdf"),
                         ("original_name", "other.docx"), ("file_sha256", "0" * 64),
                         ("mime_type", "application/pdf"), ("size_bytes", 9)):
        with pytest.raises(ValueError, match=field):
            verify_existing_manifest(row, {**record, field: value})
    with pytest.raises(ValueError, match="current file"):
        verify_existing_manifest(row, {**record, "storage_key": None})
    with pytest.raises(ValueError, match="current file"):
        verify_existing_manifest(row, {**record, "storage_key": "other/v1.docx"})


def test_complete_corpus_manifest_verifies_every_existing_record():
    rows = ingest.manifest()
    assert len(rows) == 22
    assert next(row for row in rows if row["filename"] == "IIT_11_modalites_paiement.docx")["academic_year"] == "2026-2027"
    existing = {}
    for document_id, row in enumerate(rows, 23):
        existing[row["sha256"]] = {
            "id": document_id, "checksum": row["sha256"], "version": 1,
            "title": row["title"], "document_type": row["document_type"],
            "institution": row["institution"], "program_code": row["program_code"] or None,
            "language": row["language"] or None, "academic_year": row["academic_year"] or None,
            "source_url": row["source_url"] or None, "format": "docx",
            "original_name": row["filename"], "file_sha256": row["sha256"],
            "mime_type": ingest.DOCX_MIME,
            "size_bytes": (ingest.FILES / row["filename"]).stat().st_size,
            "storage_key": f"{document_id}/v1.docx",
        }
    legacy = [{"id": 1, "title": "Old admission text", "original_name": None}]
    assert plan_manifest(rows, existing, legacy) == []
    changed = rows[10]
    existing[changed["sha256"]] = {**existing[changed["sha256"]], "academic_year": None}
    with pytest.raises(ValueError, match="academic_year"):
        plan_manifest(rows, existing, legacy)
    del existing[changed["sha256"]]
    legacy.append({"id": 2, "title": changed["title"], "original_name": None})
    with pytest.raises(ValueError, match="review versioning"):
        plan_manifest(rows, existing, legacy)


def test_local_storage_restore_is_idempotent_and_refuses_collisions(tmp_path):
    source = tmp_path / "source.docx"
    source.write_bytes(b"test document bytes")
    record = {"storage_key": "23/v1.docx", "file_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    storage = _Storage(tmp_path / "storage")
    assert stage_file(storage, source, record) == "restored-local-copy"
    assert stage_file(storage, source, record) == "present"
    storage.path(record["storage_key"]).write_bytes(b"different")
    with pytest.raises(ValueError, match="collision"):
        stage_file(storage, source, record)
