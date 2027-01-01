"""Safety checks for the controlled Corpus V3 operator script."""

import hashlib

import pytest

from scripts.ingest_corpus_v3 import stage_file, verify_target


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
        verify_target(_Connection(), "postgresql://user:pass@ep-raspy-surf-bgffta7o-pooler.c-9.eu-central-1.aws.neon.tech/neondb", "test")
    with pytest.raises(ValueError, match="database"):
        verify_target(_Connection(), "postgresql://user:pass@ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech/other", "test")
    verify_target(_Connection(), "postgresql://user:pass@ep-royal-cherry-bgk0edh9.c-9.eu-central-1.aws.neon.tech/neondb", "test")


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
