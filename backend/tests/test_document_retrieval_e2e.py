"""Opt-in SA-53 lifecycle test with the isolated test database and real Ollama."""

import os
from datetime import datetime, timedelta, timezone
from io import BytesIO
from secrets import token_hex
from tempfile import TemporaryDirectory
from uuid import uuid4

import psycopg
import pytest
from docx import Document
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

from app.core.account_security import hash_password, issue_access_token
from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.services.document_indexing import Pipeline, run_next
from app.services.document_retrieval import retrieve_passages


pytestmark = pytest.mark.skipif(os.environ.get("RUN_SA53_E2E") != "1", reason="RUN_SA53_E2E not enabled")
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _database_target(url: str) -> tuple[str, str]:
    info = conninfo_to_dict(url)
    return info["host"].casefold().replace("-pooler.", "."), info["dbname"]


def _docx(date: str) -> tuple[str, bytes, str]:
    document = Document()
    document.add_heading("Calendrier", level=1)
    document.add_paragraph(f"Le programme fictif Atlas Boréal commence le {date}.")
    content = BytesIO()
    document.save(content)
    return "atlas-boreal.docx", content.getvalue(), DOCX_MIME


@pytest.fixture
def document_api(monkeypatch, tmp_path):
    env = dotenv_values(".env")
    test_url = env.get("TEST_DATABASE_URL")
    if not test_url or not env.get("DATABASE_URL"):
        pytest.fail("Configure DATABASE_URL and a separate TEST_DATABASE_URL in backend/.env.")
    if _database_target(test_url) == _database_target(env["DATABASE_URL"]):
        pytest.fail("TEST_DATABASE_URL points to the primary database.")

    with TemporaryDirectory(dir=tmp_path) as storage_dir:
        monkeypatch.setenv("DOCUMENT_STORAGE_DIR", storage_dir)
        monkeypatch.setenv("ACCOUNT_JWT_SECRET", token_hex(32))
        get_settings.cache_clear()
        try:
            with psycopg.connect(test_url, row_factory=dict_row) as conn:
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
                try:
                    assert not conn.execute(
                        "SELECT 1 FROM document_index_job WHERE status = 'pending' LIMIT 1"
                    ).fetchone(), "Run this test with an empty pending queue so the worker only sees test jobs."
                    tag = uuid4().hex[:12]
                    user = conn.execute(
                        "INSERT INTO app_user (email, full_name, role, password_hash)"
                        " VALUES (%s, 'SA-53 test admin', 'admin', %s) RETURNING id",
                        (f"sa53-{tag}@example.com", hash_password(token_hex(24))),
                    ).fetchone()
                    program_code = f"SA53-{tag.upper()}"
                    program = conn.execute(
                        "INSERT INTO program (institution_id, code, name, level)"
                        " SELECT id, %s, 'Atlas Boreal test program', 'licence'"
                        " FROM institution WHERE code = 'IIT' RETURNING id",
                        (program_code,),
                    ).fetchone()
                    assert program, "The test database must have the IIT institution."

                    now = datetime.now(timezone.utc)
                    session_id = uuid4()
                    conn.execute(
                        "INSERT INTO account_session (id, user_id, refresh_token_hash, created_at, expires_at)"
                        " VALUES (%s, %s, %s, %s, %s)",
                        (session_id, user["id"], token_hex(32), now, now + timedelta(minutes=15)),
                    )
                    settings = get_settings()
                    token = issue_access_token(user["id"], session_id, settings, now)
                    app = create_app()
                    app.dependency_overrides[get_db] = lambda: conn
                    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as client:
                        yield client, conn, program_code, settings.api_v1_prefix
                finally:
                    conn.rollback()
        finally:
            get_settings.cache_clear()


def test_docx_lifecycle_uses_real_indexing_and_semantic_retrieval(document_api):
    client, conn, program_code, prefix = document_api
    api = f"{prefix}/admin/documents"
    title = "SA-53 — Atlas Boréal"
    question = "À quelle date commence le programme Atlas Boréal ?"
    filters = {"institution": "IIT", "program_code": program_code, "document_types": ["academic_program"]}
    pipeline = Pipeline()

    upload = client.post(api, data={"title": title, "institution": "IIT", "program_code": program_code,
                                   "document_type": "academic_program", "language": "fr"},
                         files={"file": _docx("14 septembre")})
    assert upload.status_code == 201, upload.text
    assert upload.json()["publication_status"] == "draft"
    document_id = upload.json()["id"]
    path = f"{api}/{document_id}"
    assert retrieve_passages(conn, question, **filters) == []

    publish = client.post(f"{path}/publish")
    assert publish.status_code == 200, publish.text
    assert client.get(f"{path}/index-jobs").json()["items"][0]["status"] == "pending"
    indexed = run_next(conn, pipeline)
    assert indexed and (indexed["document_id"], indexed.get("result")) == (document_id, "indexed"), indexed
    assert client.get(f"{path}/index-jobs").json()["indexed_passages"] == 1
    [first] = retrieve_passages(conn, question, **filters)
    assert (first.document_id, first.document_version, first.title) == (document_id, 1, title)
    assert "14 septembre" in first.content and first.heading_path == "Calendrier"
    assert retrieve_passages(conn, question, **{**filters, "document_types": ["regulation"]}) == []

    replacement = client.post(f"{path}/versions", files={"file": _docx("3 octobre")})
    assert replacement.status_code == 201, replacement.text
    assert retrieve_passages(conn, question, **filters) == []
    reindexed = run_next(conn, pipeline)
    assert reindexed and (reindexed["document_id"], reindexed.get("result")) == (document_id, "indexed"), reindexed
    assert client.get(f"{path}/index-jobs").json()["indexed_passages"] == 1
    [current] = retrieve_passages(conn, question, **filters)
    assert current.document_version == 2 and "3 octobre" in current.content

    withdrawn = client.post(f"{path}/withdraw")
    assert withdrawn.status_code == 200, withdrawn.text
    assert retrieve_passages(conn, question, **filters) == []
    removed = run_next(conn, pipeline)
    assert removed and (removed["document_id"], removed.get("result")) == (document_id, "removed"), removed
    assert client.get(f"{path}/index-jobs").json()["indexed_passages"] == 0
