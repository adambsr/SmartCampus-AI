"""The importer must validate libpq targets before any database connection."""
import hashlib
import json
import sys

import pytest

from scripts import import_payment_schedules as importer


BASE = 'postgresql://reviewer:secret@ep-direct.example.neon.tech/smartcampus'
SECURE = BASE + '?sslmode=require&channel_binding=require'


@pytest.mark.parametrize('url', [
    BASE,
    SECURE,
    BASE + '?channel_binding=require&sslmode=verify-full',
    BASE + '?sslmode=verify-ca',
])
def test_secure_direct_options_preserve_target_digest(url):
    expected = hashlib.sha256(b'ep-direct.example.neon.tech:5432:/smartcampus:reviewer').hexdigest()
    assert importer.validated_target(url) == expected


@pytest.mark.parametrize('suffix', [
    '?host=other.example', '?hostaddr=127.0.0.1', '?port=6432',
    '?dbname=other', '?user=other', '?service=other', '?options=-csearch_path=other',
    '?sslrootcert=other', '?connect_timeout=100',
    '?sslmode=require&sslmode=disable', '?sslmode=require&%73slmode=disable',
    '?sslmode=require&channel_binding=require&channel_binding=disable',
    '?sslmode=disable', '?sslmode=allow', '?sslmode=prefer',
    '?channel_binding=prefer&sslmode=require', '?channel_binding=disable&sslmode=require',
    '?channel_binding=require', '?sslmode=', '?sslmode=require&&channel_binding=require',
    '#fragment',
])
def test_unsafe_or_ambiguous_connection_options_are_refused(suffix):
    with pytest.raises((ValueError, importer.psycopg.Error)):
        importer.validated_target(BASE + suffix)


@pytest.mark.parametrize('url', [
    'postgresql://reviewer:secret@ep-one.example,ep-two.example/smartcampus',
    'postgresql://reviewer:secret@ep-direct.example/smartcampus/other',
    'postgresql://reviewer:secret@ep-direct.example/',
    'postgresql://reviewer:secret@ep-direct.example/smartcampus?sslmode=require&host=other',
    'postgresql://reviewer:secret@ep-direct.example:bad/smartcampus',
])
def test_connection_target_must_be_single_and_explicit(url):
    with pytest.raises((ValueError, importer.psycopg.Error)):
        importer.validated_target(url)


class FakeConnection:
    def __init__(self):
        self.statements = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def execute(self, statement):
        self.statements.append(statement)
        return self

    def fetchone(self):
        return {'version_num': '0026_payment_schedules'}


def test_secure_dry_run_is_read_only_and_apply_still_requires_reviewed_digests(monkeypatch, capsys):
    for key in list(importer.os.environ):
        if key.startswith('PG'):
            monkeypatch.delenv(key)
    monkeypatch.setenv('DATABASE_URL', SECURE)
    monkeypatch.setattr(importer, 'load_source', lambda _: ('a' * 64, []))
    calls = []
    conn = FakeConnection()

    def connect(url, **kwargs):
        calls.append((url, kwargs))
        return conn

    monkeypatch.setattr(importer.psycopg, 'connect', connect)
    monkeypatch.setattr(importer, 'import_rows', lambda _, rows, *, actor_id, apply: {'pending': 0})
    monkeypatch.setattr(sys, 'argv', ['import_payment_schedules', '--dry-run', '--authorize-database-read', '--actor-id', '1'])
    importer.main()
    report = json.loads(capsys.readouterr().out)
    assert report['mode'] == 'read_only_dry_run'
    assert report['target_sha256'] == importer.validated_target(BASE)
    assert calls == [(SECURE, {'row_factory': importer.dict_row, 'connect_timeout': 5})]
    assert conn.statements[0] == 'SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY'

    for arguments in [
        ['--dry-run', '--actor-id', '1'],
        ['--apply', '--authorize-database-read', '--actor-id', '1'],
        ['--apply', '--authorize-database-read', '--authorize-database-write', '--actor-id', '1',
         '--expected-source-sha256', 'b' * 64, '--expected-target-sha256', report['target_sha256']],
    ]:
        monkeypatch.setattr(sys, 'argv', ['import_payment_schedules', *arguments])
        with pytest.raises(SystemExit) as refused:
            importer.main()
        assert refused.value.code == 2
        assert len(calls) == 1

    monkeypatch.setattr(sys, 'argv', ['import_payment_schedules', '--apply', '--authorize-database-read',
                                      '--authorize-database-write', '--actor-id', '1',
                                      '--expected-source-sha256', 'a' * 64,
                                      '--expected-target-sha256', 'b' * 64])
    with pytest.raises(SystemExit) as refused:
        importer.main()
    assert refused.value.code == 2
    assert len(calls) == 1

    monkeypatch.setattr(sys, 'argv', ['import_payment_schedules', '--apply', '--authorize-database-read',
                                      '--authorize-database-write', '--actor-id', '1',
                                      '--expected-source-sha256', 'a' * 64,
                                      '--expected-target-sha256', report['target_sha256']])
    importer.main()
    assert json.loads(capsys.readouterr().out)['mode'] == 'committed_review_only'
    assert len(calls) == 2
    assert conn.statements.count('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY') == 1


def test_inherited_pg_override_is_rejected_before_connection(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', SECURE)
    monkeypatch.setenv('PGHOST', 'other.example')
    monkeypatch.setattr(importer, 'load_source', lambda _: ('a' * 64, []))
    monkeypatch.setattr(importer.psycopg, 'connect', lambda *_args, **_kwargs: pytest.fail('must not connect'))
    monkeypatch.setattr(sys, 'argv', ['import_payment_schedules', '--dry-run', '--authorize-database-read', '--actor-id', '1'])
    with pytest.raises(SystemExit) as refused:
        importer.main()
    assert refused.value.code == 2


def test_default_offline_check_never_opens_a_connection(monkeypatch, capsys):
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setattr(importer, 'load_source', lambda _: ('a' * 64, []))
    monkeypatch.setattr(importer.psycopg, 'connect', lambda *_args, **_kwargs: pytest.fail('must not connect'))
    monkeypatch.setattr(sys, 'argv', ['import_payment_schedules'])
    importer.main()
    assert json.loads(capsys.readouterr().out)['source_sha256'] == 'a' * 64
