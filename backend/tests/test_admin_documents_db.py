"""SA-41/SA-42 workflow against a real, disposable PostgreSQL database.

Skipped unless DOCUMENTS_TEST_DATABASE_URL points to a local throwaway database that
is migrated to head (0011_document_management or later). Never point it at Neon:
the tests write rows (they delete them again afterwards).
"""
import os
from urllib.parse import urlparse
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app.api.v1.dependencies import require_admin
from app.api.v1.endpoints import admin_documents
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from tests.test_admin_documents import FORM, PDF, URL, docx_bytes

DB_URL = os.environ.get("DOCUMENTS_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")


def _assert_disposable(url: str) -> None:
    parsed = urlparse(url)
    host = (parsed.hostname or "") + " " + parsed.query
    if "neon" in host or "neondb" in parsed.path:
        pytest.fail("DOCUMENTS_TEST_DATABASE_URL must be a local throwaway database, not Neon")


@pytest.fixture
def env(monkeypatch, tmp_path):
    _assert_disposable(DB_URL)
    conn = psycopg.connect(DB_URL, row_factory=dict_row, autocommit=False)
    tag = uuid4().hex[:6].upper()
    a = conn.execute("INSERT INTO institution (code, name) VALUES (%s, 'Test A') RETURNING id", (f"A{tag}",)).fetchone()["id"]
    b = conn.execute("INSERT INTO institution (code, name) VALUES (%s, 'Test B') RETURNING id", (f"B{tag}",)).fetchone()["id"]
    conn.execute("INSERT INTO program (institution_id, code, name, level) VALUES"
                 " (%s, %s, 'Prog A', 'licence'), (%s, %s, 'Prog B', 'licence')",
                 (a, f"PA-{tag}", b, f"PB-{tag}"))
    admin = conn.execute("INSERT INTO app_user (email, full_name, role) VALUES (%s, 'Admin', 'admin')"
                         " RETURNING id, role", (f"admin-{tag}@example.com",)).fetchone()
    conn.commit()
    settings = Settings(_env_file=None, document_storage_dir=tmp_path / "storage", document_max_upload_mb=1)
    monkeypatch.setattr(admin_documents, "get_settings", lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: conn)
    monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: admin)
    try:
        with TestClient(app) as client:
            yield client, conn, tag, admin, tmp_path / "storage"
    finally:
        conn.rollback()
        conn.execute("DELETE FROM source_document WHERE institution_id IN (%s, %s)", (a, b))
        conn.execute("DELETE FROM program WHERE institution_id IN (%s, %s)", (a, b))
        conn.execute("DELETE FROM institution WHERE id IN (%s, %s)", (a, b))
        conn.execute("DELETE FROM app_user WHERE id = %s", (admin["id"],))
        conn.commit()
        conn.close()


def upload(client, tag, **extra):
    data = {**FORM, "institution": f"a{tag}".lower(), **extra}
    return client.post(URL, data=data, files={"file": ("Frais 2026.pdf", PDF, "application/pdf")})


def test_full_document_lifecycle(env) -> None:
    client, conn, tag, admin, storage = env
    created = upload(client, tag, program_code=f"pa-{tag}".lower())
    assert created.status_code == 201, created.text
    doc = created.json()
    assert doc["publication_status"] == "draft" and doc["version"] == 1 and doc["has_file"]
    assert doc["institution"] == f"A{tag}" and doc["program_code"] == f"PA-{tag}"
    assert doc["external_id"].startswith("upload-") and doc["source_url"] is None
    assert doc["created_by"] == admin["id"] and doc["files"][0]["original_name"] == "Frais 2026.pdf"
    assert (storage / f"{doc['id']}" / "v1.pdf").read_bytes() == PDF
    path = f"{URL}/{doc['id']}"

    edited = client.patch(path, json={"title": "Frais de scolarité 2026-2027", "program_code": None})
    assert edited.status_code == 200
    assert edited.json()["title"] == "Frais de scolarité 2026-2027" and edited.json()["program_code"] is None

    published = client.post(f"{path}/publish").json()
    assert published["publication_status"] == "published" and published["published_by"] == admin["id"]
    assert client.post(f"{path}/publish").json()["error"]["code"] == "DOCUMENT_ALREADY_PUBLISHED"

    same = client.post(f"{path}/versions", files={"file": ("again.pdf", PDF, "application/pdf")})
    assert same.status_code == 409 and same.json()["error"]["code"] == "DOCUMENT_UNCHANGED"
    word = docx_bytes()
    v2 = client.post(f"{path}/versions", files={"file": ("frais.docx", word, "application/octet-stream")})
    assert v2.status_code == 201, v2.text
    body = v2.json()
    assert body["version"] == 2 and body["format"] == "docx" and body["publication_status"] == "published"
    assert [f["version"] for f in body["files"]] == [2, 1]

    latest = client.get(f"{path}/file")
    assert latest.status_code == 200 and latest.content == word
    assert "frais.docx" in latest.headers["content-disposition"]
    assert client.get(f"{path}/file", params={"version": 1}).content == PDF
    assert client.get(f"{path}/file", params={"version": 9}).status_code == 404

    withdrawn = client.post(f"{path}/withdraw").json()
    assert withdrawn["publication_status"] == "withdrawn" and withdrawn["withdrawn_by"] == admin["id"]
    blocked = client.post(f"{path}/versions", files={"file": ("v3.pdf", PDF + b"x", "application/pdf")})
    assert blocked.json()["error"]["code"] == "DOCUMENT_WITHDRAWN"
    again = client.post(f"{path}/publish").json()
    assert again["publication_status"] == "published" and again["withdrawn_at"] is None
    assert client.get(path).json()["files"][0]["version"] == 2


def test_list_filters_and_paging(env) -> None:
    client, conn, tag, admin, storage = env
    ids = [upload(client, tag, title=f"Document {n}").json()["id"] for n in range(3)]
    client.post(f"{URL}/{ids[0]}/publish")
    institution = f"A{tag}"
    everything = client.get(URL, params={"institution": institution}).json()
    assert everything["total"] == 3
    drafts = client.get(URL, params={"institution": institution, "publication_status": "draft"}).json()
    assert drafts["total"] == 2 and ids[0] not in [d["id"] for d in drafts["items"]]
    page = client.get(URL, params={"institution": institution, "limit": 1, "offset": 1}).json()
    assert page["total"] == 3 and len(page["items"]) == 1
    found = client.get(URL, params={"institution": institution, "q": "document 2"}).json()
    assert [d["id"] for d in found["items"]] == [ids[2]]


def test_invalid_references_and_unknown_documents(env) -> None:
    client, conn, tag, admin, storage = env
    other = upload(client, tag, program_code=f"PB-{tag}")
    assert other.status_code == 422 and other.json()["error"]["details"][0]["reason"] == "other_institution"
    missing = upload(client, tag, institution="ZZZ")
    assert missing.status_code == 422 and missing.json()["error"]["details"][0]["reason"] == "unknown_institution"
    assert not storage.exists() or [p for p in storage.rglob("*") if p.is_file()] == []
    for method, suffix in [("get", ""), ("patch", ""), ("post", "/publish"), ("post", "/withdraw"), ("get", "/file")]:
        response = client.request(method, f"{URL}/999999999{suffix}", json={"title": "Nothing"} if method == "patch" else None)
        assert response.status_code == 404, (method, suffix)


def test_withdrawn_document_cannot_be_withdrawn_twice(env) -> None:
    client, conn, tag, admin, storage = env
    doc = upload(client, tag).json()
    assert client.post(f"{URL}/{doc['id']}/withdraw").status_code == 200
    second = client.post(f"{URL}/{doc['id']}/withdraw")
    assert second.status_code == 409 and second.json()["error"]["code"] == "DOCUMENT_ALREADY_WITHDRAWN"
