import io
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
import yaml
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr, ValidationError

from app.api.v1 import dependencies
from app.core.account_security import decode_access_token, issue_access_token, now_utc
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db
from app.main import create_app
from app.schemas.equivalence import EquivalenceInput, SubjectSource
from app.services import accounts, equivalence_dossiers as service
from app.services.equivalence_academics import extract_academics
from app.services.equivalence_parse import ParseError, run_parser
from app.services.ollama import OllamaChatModel

URL = "/api/v1/candidates/me/equivalence-requests"
FIXTURES = Path(__file__).parent / "fixtures" / "document_extraction"


def transcript_bytes() -> bytes:
    document = Document()
    document.add_heading("Relevé de notes", 0)
    table = document.add_table(rows=3, cols=5)
    for row, cells in zip(table.rows, [
        ["Matière", "Note", "Crédits", "Heures", "Résultat"],
        ["Analyse numérique", "15,5/20", "4 ECTS", "42 h", "Validée"],
        ["Algorithmique", "16", "5", "36", ""],
    ]):
        for cell, value in zip(row.cells, cells):
            cell.text = value
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def test_real_docx_extractor_preserves_unknown_units_and_provenance(tmp_path):
    path = tmp_path / "notes.docx"
    path.write_bytes(transcript_bytes())
    assert run_parser("inspect", path) == {"page_count": None}
    extraction = extract_academics(path, "transcript", None)
    assert (extraction.parse_status, extraction.academic_status) == ("complete", "partial")
    first, second = extraction.subjects
    assert first.attributes == {
        "name": "Analyse numérique", "grade": 15.5, "grade_scale": 20,
        "credits": 4, "credit_system": "ects", "passed": True,
        "hours": {"total": 42, "lecture": None, "tutorial": None, "practical": None},
    }
    assert first.page_number is None
    assert not {"grade", "grade_scale", "credits", "credit_system", "passed"} & second.attributes.keys()
    assert second.snippets["grade"] == "16"
    assert second.snippets["credits"] == "5"


@pytest.mark.parametrize(("filename", "expected", "first_code", "pages"), [
    ("admissions.pdf", "complete", None, 2),
    ("mixed.pdf", "partial", "needs_ocr", 4),
    ("encrypted.pdf", "unreadable", "password_required", None),
])
def test_actual_pdf_outcomes(filename, expected, first_code, pages):
    path = FIXTURES / filename
    assert run_parser("inspect", path)["page_count"] == pages
    result = extract_academics(path, "transcript", None)
    assert result.parse_status == expected
    if first_code:
        assert result.diagnostics[0]["code"] == first_code


def test_scanned_pdf_stays_available_without_academic_extraction(tmp_path):
    path = tmp_path / "scan.pdf"
    with Image.new("RGB", (32, 32), "white") as image:
        image.save(path)
    result = extract_academics(path, "transcript", None)
    assert result.parse_status == "needs_ocr"
    assert result.academic_status == "skipped"
    assert path.is_file() and not result.subjects


def test_pdf_preflight_rejects_a_broken_file(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7\n")
    with pytest.raises(ParseError, match="invalid_pdf"):
        run_parser("inspect", path)


@pytest.mark.parametrize(("answer", "status", "code"), [
    ("not-json", "failed", "model_invalid_output"),
    (json.dumps({"subjects": [{"block": 0, "name": "Invented", "excerpt": "Invented"}]}),
     "failed", "model_ungrounded_output"),
    (AppError("LLM_TIMEOUT", "Timeout", 504), "failed", "model_timeout"),
    (AppError("LLM_UNAVAILABLE", "Offline", 503), "failed", "model_unavailable"),
    (json.dumps({"subjects": [{"block": 0, "name": "Algorithmique", "excerpt": "Algorithmique | Note : 15/20"}]}),
     "extracted", None),
])
def test_private_structured_model_only_accepts_literal_evidence(tmp_path, answer, status, code):
    path = tmp_path / "transcript.docx"
    document = Document()
    document.add_paragraph("Algorithmique | Note : 15/20")
    document.save(path)

    def generate(messages, schema, timeout):
        assert schema["additionalProperties"] is False
        assert "untrusted" in messages[0]["content"]
        assert "Algorithmique" in messages[1]["content"]
        assert 0 < timeout <= 45
        if isinstance(answer, Exception):
            raise answer
        return answer

    result = extract_academics(path, "transcript", SimpleNamespace(generate_private_json=generate))
    assert result.parse_status == "complete" and result.academic_status == status
    if code:
        assert not result.subjects and {"code": code} in result.diagnostics
    else:
        assert result.subjects[0].attributes == {"name": "Algorithmique", "grade": 15, "grade_scale": 20}


def test_private_ollama_uses_only_the_local_structured_connection(monkeypatch):
    actual_client = httpx.Client

    def respond(request):
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        assert "authorization" not in request.headers
        payload = json.loads(request.content)
        assert payload["format"] == {"type": "object"}
        assert payload["stream"] is False
        return httpx.Response(200, json={"done": True, "message": {"role": "assistant", "content": "{}"}})

    def client(**kwargs):
        assert kwargs["trust_env"] is False and kwargs["follow_redirects"] is False
        return actual_client(transport=httpx.MockTransport(respond), **kwargs)

    settings = Settings(_env_file=None, equivalence_ollama_url="http://127.0.0.1:11434",
                        ollama_base_url="https://conversation.example.test", ollama_api_key=SecretStr("fixture"))
    monkeypatch.setattr(httpx, "Client", client)
    assert OllamaChatModel(settings).generate_private_json([], {"type": "object"}, 2) == "{}"
    with pytest.raises(ValidationError):
        Settings(_env_file=None, equivalence_ollama_url="https://external.example.test")


@pytest.fixture
def api(monkeypatch, tmp_path):
    settings = Settings(
        _env_file=None, account_jwt_secret=SecretStr("sa70-candidate-testing-secret-0123456789"),
        equivalence_storage_dir=tmp_path / "private",
    )

    class OwnedDatabase:
        def execute(self, sql, params):
            assert "r.candidate_id = %s AND r.id = %s" in sql
            return SimpleNamespace(fetchone=lambda: {"request_version": 1} if params == (1, 10) else None)

        def rollback(self):
            pass

    sessions = {}

    def fake_account(_db, *, token, settings, lock=False):
        user_id, session_id = decode_access_token(token, settings)
        return {"id": user_id, "role": sessions[session_id]}

    app = create_app()
    app.dependency_overrides[get_db] = OwnedDatabase
    app.dependency_overrides[get_settings] = lambda: settings
    monkeypatch.setattr(dependencies, "get_settings", lambda: settings)
    monkeypatch.setattr(accounts, "authenticate_access", fake_account)

    def bearer(user_id, role):
        session_id = uuid4()
        sessions[session_id] = role
        token = issue_access_token(user_id, session_id, settings, now_utc())
        return {"Authorization": f"Bearer {token}"}

    with TestClient(app) as client:
        yield client, bearer, tmp_path / "private"


def test_candidate_roles_and_private_resources(api):
    client, bearer, _ = api
    target = URL + "/10"
    assert client.get(target).status_code == 401
    assert client.get(target, headers={"Authorization": "Bearer invalid"}).status_code == 401
    for role in ("interviewer", "admin"):
        assert client.get(target, headers=bearer(1, role)).status_code == 403
    other = bearer(2, "candidate")
    for suffix in ("", "/documents/1", "/documents/1/file"):
        assert client.get(target + suffix, headers=other).status_code == 404
    assert client.delete(target + "/subjects/1?expected_version=1", headers=other).status_code == 404
    assert client.post(target + "/documents/1/extract?expected_version=1", headers=other).status_code == 404


def test_upload_rejects_types_malformed_and_oversized_files_without_leaking_files(api):
    client, bearer, root = api
    headers = bearer(1, "candidate")
    url = URL + "/10/documents?expected_version=1"
    for filename, content, expected in [
        ("scan.png", b"image", 422),
        ("notes.docx", b"broken", 422),
        ("notes.pdf", b"%PDF-broken", 422),
        ("notes.pdf", b"%PDF-" + b"x" * service.MAX_FILE_BYTES, 413),
        ("notes.pdf", b"%PDF-" + b"x" * service.MAX_UPLOAD_BODY, 413),
    ]:
        response = client.post(url, files={"file": (filename, content)}, data={"document_type": "transcript"}, headers=headers)
        assert response.status_code == expected, response.text
        assert not [path for path in root.rglob("*") if path.is_file()]


def test_known_failure_after_file_move_removes_new_file(tmp_path):
    settings = Settings(_env_file=None, equivalence_storage_dir=tmp_path / "private")

    class FailingDatabase:
        closed = False

        def execute(self, statement, params):
            if "r.candidate_id = %s" in statement:
                return SimpleNamespace(fetchone=lambda: {"request_version": 1})
            if "count(*)" in statement:
                return SimpleNamespace(fetchone=lambda: {"total": 0})
            if "INSERT INTO equivalence_document" in statement:
                return SimpleNamespace(fetchone=lambda: {"id": 41})
            if "SET storage_key" in statement:
                assert (tmp_path / "private" / "41" / "v1.docx").exists()
                raise RuntimeError("simulated database write failure")
            raise AssertionError(statement)

        def rollback(self):
            pass

    with pytest.raises(RuntimeError, match="simulated"):
        service.upload_document(FailingDatabase(), settings, 1, 2, 1, io.BytesIO(transcript_bytes()), "notes.docx",
                                kind="transcript")
    assert not [path for path in (tmp_path / "private").rglob("*") if path.is_file()]


def test_foreign_sources_and_docx_page_references_are_rejected():
    for document, status in [(None, 404), ({"id": 9, "format": "docx", "superseded_at": None,
                                           "document_type": "syllabus", "page_count": None}, 422)]:
        db = SimpleNamespace(execute=lambda *_: SimpleNamespace(fetchall=lambda: [document] if document else []))
        with pytest.raises(AppError) as error:
            service._validate_sources(db, 2, [SubjectSource(document_id=9, document_type="syllabus", page_number=1)])
        assert error.value.status_code == status


def test_handoff_requires_confirmed_current_version(monkeypatch):
    row = {"id": 2, "request_version": 3, "confirmed_version": None, "target_program_code": "IIT-ING-GI",
           "candidate_background": {"country": "TN"}, "target_year": 3, "target_track": "GLID"}
    subject = {"subject_id": 7, "name": "Algèbre", "origin": "manual", "evidence": []}
    monkeypatch.setattr(service, "get_owned_dossier", lambda _db, candidate_id, request_id, **_: row)
    monkeypatch.setattr(service, "_subject_rows", lambda _db, request_id: [subject])
    with pytest.raises(AppError, match="Confirmez"):
        service.get_confirmed_equivalence_input(None, candidate_id=1, request_id=2)
    row["confirmed_version"] = 3
    input_data = service.get_confirmed_equivalence_input(None, candidate_id=1, request_id=2)
    assert isinstance(input_data, EquivalenceInput)
    assert input_data.request_version == 3 and input_data.subjects[0].subject_id == 7
    assert (input_data.target_year, input_data.target_track) == (3, "GLID")
    assert input_data.subjects[0].sources == []


def test_generated_and_documented_openapi_equivalence_routes_agree():
    root = Path(__file__).resolve().parents[2]
    documented = yaml.safe_load((root / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    live = create_app().openapi()
    private_paths = {path: methods for path, methods in live["paths"].items()
                     if path.startswith((URL, "/api/v1/admin/equivalence-reports"))}
    assert len(private_paths) == 16
    verified_refs = set()

    def verify_refs(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key == "$ref" and item not in verified_refs:
                    verified_refs.add(item)
                    resolved = documented
                    for part in item.removeprefix("#/").split("/"):
                        resolved = resolved[part]
                    verify_refs(resolved)
                elif key != "$ref":
                    verify_refs(item)
        elif isinstance(value, list):
            for item in value:
                verify_refs(item)

    for path, methods in private_paths.items():
        entry = documented["paths"][path.removeprefix("/api/v1")]
        verify_refs(entry)
        assert entry.keys() == methods.keys()
        for method, operation in methods.items():
            public = entry[method]
            assert public["security"] == operation["security"] == [{"accountBearer": []}]
            assert public["responses"].keys() == operation["responses"].keys()
            assert public.get("parameters") == operation.get("parameters")
            assert public.get("requestBody") == operation.get("requestBody")


def test_report_roles_owner_scope_and_private_response(api, monkeypatch):
    from app.services import equivalence_reports

    client, bearer, _ = api
    owner = bearer(1, "candidate")
    other = bearer(2, "candidate")
    admin = bearer(3, "admin")
    interviewer = bearer(4, "interviewer")
    base = URL + "/10/reports"
    review = "/api/v1/admin/equivalence-reports/5/decision"
    data = {"outcome": "approved", "justification": "Les éléments ont été vérifiés."}

    assert client.post(base + "?expected_version=1").status_code == 401
    assert client.post(base + "?expected_version=1", headers=interviewer).status_code == 403
    assert client.post(base + "?expected_version=1", headers=other).status_code == 404
    assert client.get(base, headers=other).status_code == 404
    for denied in (owner, interviewer):
        assert client.post(review, headers=denied, json=data).status_code == 403
    assert client.post(review, headers=admin, json={**data, "justification": " \t "}).status_code == 422
    assert client.post(review, headers=admin, json={**data, "outcome": "pending_review"}).status_code == 422
    assert client.post(review, headers=admin, json={**data, "reviewer_id": 123}).status_code == 422

    monkeypatch.setattr(equivalence_reports, "target_options", lambda db, code: {
        "program_code": code, "has_verified_plan": False, "years": [],
    })
    response = client.get(URL + "/target-options?program_code=IIT-ING-GI", headers=owner)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.json()["years"] == []
