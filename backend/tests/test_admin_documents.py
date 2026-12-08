"""SA-41/SA-42 tests: access rules, upload validation and file storage.

These tests use the fake account database and never touch a real database. The full
document workflow against PostgreSQL is in test_admin_documents_db.py.
"""
import io
import zipfile
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.v1 import dependencies
from app.api.v1.endpoints import admin_documents
from app.core.account_security import issue_access_token
from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import get_db
from app.main import app
from app.services import documents as service
from app.services.document_storage import LocalDocumentStorage
from tests.test_account_auth import FakeConnection, _headers

URL = "/api/v1/admin/documents"
PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"


def docx_bytes(text: str = "Frais") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("[Content_Types].xml", "<Types/>")
        archive.writestr("word/document.xml", f"<w:document><w:t>{text}</w:t></w:document>")
    return buffer.getvalue()


@pytest.fixture
def api(monkeypatch, tmp_path):
    db = FakeConnection()
    settings = Settings(_env_file=None, account_jwt_secret=SecretStr("sa41-test-account-secret-with-32-bytes"),
                        document_storage_dir=tmp_path / "storage", document_max_upload_mb=1)
    monkeypatch.setattr(dependencies, "get_settings", lambda: settings)
    monkeypatch.setattr(admin_documents, "get_settings", lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    now = datetime.now(timezone.utc)
    calls = []

    def auth(role="admin"):
        user = db.user(f"account{db.next_user_id}@example.com", role, None)
        user["password_hash"] = "synthetic"
        sid = uuid4()
        db.sessions[sid] = {"user_id": user["id"], "revoked_at": None, "expires_at": now + timedelta(hours=1),
                            "refresh_token_hash": "synthetic"}
        return user, _headers(issue_access_token(user["id"], sid, settings, now))

    def record(name):
        def fake(*args, **kwargs):
            calls.append((name, kwargs))
            if "stream" in kwargs:
                kwargs["stream"].read()
            return {"total": 0, "items": []} if name == "list" else DETAIL
        return fake

    for name, attr in [("list", "list_documents"), ("get", "get_document"), ("create", "create_document"),
                       ("update", "update_document"), ("version", "add_version"),
                       ("publish", "publish"), ("withdraw", "withdraw")]:
        monkeypatch.setattr(service, attr, record(name))
    with TestClient(app) as client:
        yield client, auth, calls


DETAIL = {
    "id": 7, "external_id": "upload-abc", "title": "Frais 2026-2027", "document_type": "tuition_fees",
    "format": "pdf", "institution": "IIT", "program_code": None, "language": "fr",
    "academic_year": "2026-2027", "version": 1, "publication_status": "draft",
    "processing_status": "active", "source_url": None, "has_file": True, "published_at": None,
    "updated_at": datetime(2026, 12, 8, tzinfo=timezone.utc), "created_at": datetime(2026, 12, 8, tzinfo=timezone.utc),
    "files": [],
}
FORM = {"title": "Frais 2026-2027", "document_type": "tuition_fees", "institution": "IIT",
        "language": "fr", "academic_year": "2026-2027"}


def test_every_route_requires_an_administrator(api) -> None:
    client, auth, calls = api
    routes = [("get", URL), ("get", f"{URL}/7"), ("patch", f"{URL}/7"), ("post", f"{URL}/7/publish"),
              ("post", f"{URL}/7/withdraw"), ("get", f"{URL}/7/file"), ("post", URL), ("post", f"{URL}/7/versions")]
    _, candidate = auth("candidate")
    _, interviewer = auth("interviewer")
    for method, path in routes:
        assert client.request(method, path).status_code == 401
        for headers in (candidate, interviewer):
            response = client.request(method, path, headers=headers)
            assert response.status_code == 403, (method, path)
            assert response.json()["error"]["code"] == "FORBIDDEN"
    assert calls == []


def test_admin_upload_passes_validated_fields_and_actor(api) -> None:
    client, auth, calls = api
    admin, headers = auth()
    response = client.post(URL, headers=headers, data={**FORM, "program_code": ""},
                           files={"file": ("frais.pdf", PDF, "application/pdf")})
    assert response.status_code == 201
    name, kwargs = calls[-1]
    assert name == "create" and kwargs["actor_id"] == admin["id"]
    assert kwargs["data"].program_code is None and kwargs["data"].academic_year == "2026-2027"
    assert kwargs["filename"] == "frais.pdf"


@pytest.mark.parametrize("field,value", [("document_type", "menu"), ("academic_year", "2026-2028"),
                                         ("title", "ab"), ("academic_year", "26-27")])
def test_upload_rejects_invalid_details(api, field, value) -> None:
    client, auth, calls = api
    _, headers = auth()
    response = client.post(URL, headers=headers, data={**FORM, field: value},
                           files={"file": ("frais.pdf", PDF, "application/pdf")})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert any(field in d["field"] for d in response.json()["error"]["details"])
    assert calls == []


def test_update_needs_at_least_one_known_field(api) -> None:
    client, auth, calls = api
    _, headers = auth()
    assert client.patch(f"{URL}/7", headers=headers, json={}).status_code == 422
    assert client.patch(f"{URL}/7", headers=headers, json={"status": "published"}).status_code == 422
    assert client.patch(f"{URL}/7", headers=headers, json={"title": None}).status_code == 422
    response = client.patch(f"{URL}/7", headers=headers, json={"program_code": None, "language": "en"})
    assert response.status_code == 200
    assert calls[-1][1]["changes"].model_dump(exclude_unset=True) == {"program_code": None, "language": "en"}


def test_publish_withdraw_and_list_reach_the_service(api) -> None:
    client, auth, calls = api
    admin, headers = auth()
    assert client.post(f"{URL}/7/publish", headers=headers).status_code == 200
    assert client.post(f"{URL}/7/withdraw", headers=headers).status_code == 200
    assert client.get(URL, headers=headers, params={"publication_status": "draft", "institution": "iit"}).json() == {"total": 0, "items": []}
    assert client.get(URL, headers=headers, params={"publication_status": "deleted"}).status_code == 422
    assert [c[0] for c in calls] == ["publish", "withdraw", "list"]
    assert calls[0][1] == {"actor_id": admin["id"], "document_id": 7}


# Storage ---------------------------------------------------------------------

def storage(tmp_path, max_bytes=1024 * 1024) -> LocalDocumentStorage:
    return LocalDocumentStorage(tmp_path / "docs", max_bytes)


def test_storage_accepts_pdf_and_docx_and_moves_them_into_place(tmp_path) -> None:
    store = storage(tmp_path)
    upload = store.receive(io.BytesIO(PDF), "C:\\Users\\me\\Frais 2026.PDF")
    assert (upload.original_name, upload.format, upload.size_bytes) == ("Frais 2026.PDF", "pdf", len(PDF))
    key = store.store(upload, 12, 1)
    assert key == "12/v1.pdf" and store.path(key).read_bytes() == PDF
    word = store.receive(io.BytesIO(docx_bytes()), "reglement.docx")
    assert word.format == "docx" and word.mime_type.endswith("wordprocessingml.document")
    store.discard(word)
    assert [p.name for p in (tmp_path / "docs").iterdir() if p.is_file()] == []


@pytest.mark.parametrize("name,content,reason", [
    ("notes.txt", b"hello", "unsupported_type"),
    (None, PDF, "unsupported_type"),
    ("fake.pdf", b"not a pdf", "content_mismatch"),
    ("fake.docx", PDF, "content_mismatch"),
    ("empty.pdf", b"", "empty"),
])
def test_storage_rejects_bad_files_and_leaves_nothing_behind(tmp_path, name, content, reason) -> None:
    store = storage(tmp_path)
    with pytest.raises(AppError) as error:
        store.receive(io.BytesIO(content), name)
    assert error.value.details[0]["reason"] == reason
    assert not (tmp_path / "docs").exists() or list((tmp_path / "docs").iterdir()) == []


def test_storage_limits_size(tmp_path) -> None:
    store = storage(tmp_path, max_bytes=10)
    with pytest.raises(AppError) as error:
        store.receive(io.BytesIO(PDF), "big.pdf")
    assert error.value.status_code == 413
    assert list((tmp_path / "docs").iterdir()) == []


def test_storage_keys_cannot_escape_the_folder(tmp_path) -> None:
    store = storage(tmp_path)
    with pytest.raises(AppError):
        store.path("../../secrets.env")
