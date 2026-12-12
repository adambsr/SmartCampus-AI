"""Owner-scoped persistence and SA-71 handoff for candidate equivalence dossiers."""

import json
import logging
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore
from typing import BinaryIO
from uuid import uuid4

from psycopg import Connection, InterfaceError, OperationalError
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.equivalence import CandidateSubject, EquivalenceInput, SubjectSource
from app.schemas.equivalence_dossier import DossierCreate, DossierUpdate
from app.services.document_storage import LocalDocumentStorage
from app.services.equivalence_academics import MAX_SUBJECTS, extract_academics
from app.services.equivalence_parse import ParseError, run_parser
from app.services.ollama import OllamaChatModel

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_UPLOAD_BODY = 11 * 1024 * 1024
MAX_FILES = 20
_processing = BoundedSemaphore(1)
_logger = logging.getLogger(__name__)
_SUMMARY = """r.id, r.program_id, p.code AS target_program_code, p.name AS target_program_name,
              i.code AS target_institution, r.target_year, r.target_track, r.request_version, r.confirmed_at,
              r.confirmed_version, r.created_at, r.updated_at"""
_FROM = """FROM equivalence_request r JOIN program p ON p.id = r.program_id
           JOIN institution i ON i.id = p.institution_id"""
_DOCUMENT_COLUMNS = """id, document_type, original_name, format, mime_type, size_bytes,
                       page_count, parse_status, academic_status, diagnostics, created_at, superseded_at"""


def _not_found() -> AppError:
    return AppError("EQUIVALENCE_NOT_FOUND", "Cette ressource est introuvable.", 404)


def _conflict() -> AppError:
    return AppError("EQUIVALENCE_VERSION_CONFLICT", "Le dossier a changé. Rechargez-le avant de réessayer.", 409)


def _invalid(code: str, message: str, field: str) -> AppError:
    return AppError(code, message, 422, [{"field": field, "reason": code}])


@contextmanager
def _processing_slot():
    if not _processing.acquire(blocking=False):
        raise AppError("EQUIVALENCE_EXTRACTION_BUSY", "Une lecture est déjà en cours. Réessayez.", 503)
    try:
        yield
    finally:
        _processing.release()


def _validate_text(values: list[str], field: str) -> None:
    if any("\x00" in value for value in values):
        raise _invalid("EQUIVALENCE_INVALID_TEXT", "Le texte contient un caractère invalide.", field)


def get_owned_dossier(db: Connection, candidate_id: int, request_id: int, *, expected: int | None = None,
           share: bool = False) -> dict:
    lock = " FOR UPDATE OF r" if expected is not None else " FOR SHARE OF r" if share else ""
    row = db.execute(
        f"SELECT {_SUMMARY}, r.background AS candidate_background {_FROM}"
        f" WHERE r.candidate_id = %s AND r.id = %s{lock}",
        (candidate_id, request_id),
    ).fetchone()
    if row is None:
        raise _not_found()
    if expected is not None and row["request_version"] != expected:
        raise _conflict()
    return row


def _program_id(db: Connection, code: str) -> int:
    _validate_text([code], "target_program_code")
    program = db.execute(
        """SELECT id FROM program WHERE code = upper(%s) AND is_active AND level = 'ingenieur'
           FOR SHARE""",
        (code,),
    ).fetchone()
    if program is None:
        raise _invalid("EQUIVALENCE_INVALID_PROGRAM", "Choisissez une formation d’ingénieur active.", "target_program_code")
    return program["id"]


def _advance(db: Connection, request_id: int) -> None:
    db.execute(
        """UPDATE equivalence_request SET request_version = request_version + 1,
           confirmed_at = NULL, confirmed_version = NULL, updated_at = statement_timestamp() WHERE id = %s""",
        (request_id,),
    )


def list_dossiers(db: Connection, candidate_id: int, limit: int, offset: int) -> dict:
    items = db.execute(
        f"""SELECT {_SUMMARY} {_FROM} WHERE r.candidate_id = %s
            ORDER BY r.updated_at DESC, r.id DESC LIMIT %s OFFSET %s""",
        (candidate_id, limit, offset),
    ).fetchall()
    total = db.execute("SELECT count(*) AS total FROM equivalence_request WHERE candidate_id = %s",
                       (candidate_id,)).fetchone()["total"]
    return {"items": items, "total": total}


def _document(db: Connection, request_id: int, document_id: int) -> dict:
    row = db.execute(
        f"""SELECT {_DOCUMENT_COLUMNS}, storage_key, sha256, extracted_at FROM equivalence_document
            WHERE request_id = %s AND id = %s""",
        (request_id, document_id),
    ).fetchone()
    if row is None:
        raise _not_found()
    return row


def _subject_rows(db: Connection, request_id: int) -> list[dict]:
    rows = db.execute(
        """SELECT id AS subject_id, attributes, origin FROM equivalence_subject
           WHERE request_id = %s ORDER BY id""",
        (request_id,),
    ).fetchall()
    references = db.execute(
        """SELECT s.subject_id, s.document_id, d.document_type, s.page_number, s.evidence
           FROM equivalence_subject_source s JOIN equivalence_document d
             ON (s.request_id, s.document_id) = (d.request_id, d.id)
           WHERE s.request_id = %s ORDER BY s.id""",
        (request_id,),
    ).fetchall()
    subjects = {row["subject_id"]: {**row["attributes"], "subject_id": row["subject_id"],
                                  "origin": row["origin"], "extraction_confidence": None,
                                  "sources": [], "evidence": []} for row in rows}
    for reference in references:
        subject = subjects[reference["subject_id"]]
        source = {key: reference[key] for key in ("document_id", "document_type", "page_number")}
        subject["sources"].append(source)
        if reference["evidence"]:
            subject["evidence"].append({**source, "snippets": reference["evidence"]})
    return list(subjects.values())


def get_detail(db: Connection, candidate_id: int, request_id: int) -> dict:
    request = get_owned_dossier(db, candidate_id, request_id, share=True)
    request["has_reports"] = _has_reports(db, request_id)
    request["documents"] = db.execute(
        f"SELECT {_DOCUMENT_COLUMNS} FROM equivalence_document WHERE request_id = %s ORDER BY id",
        (request_id,),
    ).fetchall()
    request["subjects"] = _subject_rows(db, request_id)
    return request


def _has_reports(db: Connection, request_id: int) -> bool:
    return db.execute(
        "SELECT 1 FROM equivalence_report WHERE request_id = %s LIMIT 1", (request_id,),
    ).fetchone() is not None


def create_dossier(db: Connection, candidate_id: int, body: DossierCreate) -> dict:
    program_id = _program_id(db, body.target_program_code)
    background = body.candidate_background.model_dump()
    _validate_text([value for value in background.values() if isinstance(value, str)], "candidate_background")
    request_id = db.execute(
        """INSERT INTO equivalence_request (candidate_id, program_id, background, target_year, target_track)
           VALUES (%s, %s, %s, %s, %s) RETURNING id""",
        (candidate_id, program_id, Jsonb(background), body.target_year, body.target_track),
    ).fetchone()["id"]
    return get_detail(db, candidate_id, request_id)


def update_dossier(db: Connection, candidate_id: int, request_id: int, expected: int, body: DossierUpdate) -> dict:
    row = get_owned_dossier(db, candidate_id, request_id, expected=expected)
    program_id = row["program_id"]
    if body.target_program_code and body.target_program_code.upper() != row["target_program_code"]:
        if _has_reports(db, request_id):
            raise AppError("EQUIVALENCE_PROGRAM_LOCKED",
                           "Créez une nouvelle demande pour une autre formation.", 409)
        program_id = _program_id(db, body.target_program_code)
    program_changed = program_id != row["program_id"]
    year = body.target_year if body.target_year is not None else (1 if program_changed else row["target_year"])
    track = row["target_track"]
    if "target_track" in body.model_fields_set:
        track = body.target_track
    elif program_changed or year != row["target_year"]:
        track = None
    background = body.candidate_background.model_dump() if body.candidate_background else row["candidate_background"]
    if program_changed or (year, track) != (row["target_year"], row["target_track"]) or background != row["candidate_background"]:
        _validate_text([value for value in background.values() if isinstance(value, str)], "candidate_background")
        db.execute(
            """UPDATE equivalence_request SET program_id = %s, background = %s, target_year = %s, target_track = %s
               WHERE id = %s""",
            (program_id, Jsonb(background), year, track, request_id),
        )
        _advance(db, request_id)
    return get_detail(db, candidate_id, request_id)


def storage_for(settings: Settings) -> LocalDocumentStorage:
    root = settings.equivalence_storage_dir
    if root is None and settings.environment.casefold() in {"development", "test"}:
        root = Path(__file__).resolve().parents[2] / "storage" / "equivalence"
    if root is None:
        raise AppError("EQUIVALENCE_STORAGE_UNAVAILABLE", "Le stockage des pièces est indisponible.", 503)
    root = root.resolve()
    official = settings.document_storage_dir.resolve()
    if root == official or root in official.parents or official in root.parents:
        raise AppError("EQUIVALENCE_STORAGE_UNAVAILABLE", "Le stockage des pièces est indisponible.", 503)
    return LocalDocumentStorage(root, MAX_FILE_BYTES)


def get_document(db: Connection, candidate_id: int, request_id: int, document_id: int) -> dict:
    get_owned_dossier(db, candidate_id, request_id)
    return _document(db, request_id, document_id)


def file_for_download(db: Connection, settings: Settings, candidate_id: int,
                      request_id: int, document_id: int) -> tuple[Path, dict]:
    document = get_document(db, candidate_id, request_id, document_id)
    path = storage_for(settings).path(document["storage_key"])
    if not path.is_file():
        raise _not_found()
    return path, document


def _remove_uncommitted(storage: LocalDocumentStorage, key: str) -> None:
    try:
        storage.delete(key)
    except OSError:
        _logger.warning("Could not remove an uncommitted equivalence upload")


def upload_document(
    db: Connection, settings: Settings, candidate_id: int, request_id: int, expected: int,
    stream: BinaryIO, filename: str | None, *, kind: str | None = None, replace_id: int | None = None,
) -> dict:
    row = get_owned_dossier(db, candidate_id, request_id)
    if row["request_version"] != expected:
        raise _conflict()
    if replace_id is not None:
        _document(db, request_id, replace_id)
    if filename and any(ord(char) < 32 or ord(char) == 127 for char in filename):
        raise _invalid("INVALID_DOCUMENT_FILE", "Le nom du fichier est invalide.", "file")
    storage = storage_for(settings)
    db.rollback()
    try:
        upload = storage.receive(stream, filename)
    except OSError:
        raise AppError("EQUIVALENCE_STORAGE_UNAVAILABLE", "Le stockage des pièces est indisponible.", 503) from None
    key = None
    committing = False
    try:
        try:
            with _processing_slot():
                page_count = run_parser("inspect", upload.temp_path)["page_count"]
        except ParseError as error:
            raise AppError("INVALID_DOCUMENT_FILE", "Le document est invalide ou dépasse les limites de lecture.",
                           422, [{"field": "file", "reason": str(error)}]) from None
        get_owned_dossier(db, candidate_id, request_id, expected=expected)
        if replace_id is not None:
            old = _document(db, request_id, replace_id)
            if old["superseded_at"] is not None:
                raise _conflict()
            if old["sha256"] == upload.sha256:
                return get_detail(db, candidate_id, request_id)
            kind = old["document_type"]
        count = db.execute("SELECT count(*) AS total FROM equivalence_document WHERE request_id = %s",
                           (request_id,)).fetchone()["total"]
        if count >= MAX_FILES:
            raise _invalid("EQUIVALENCE_DOCUMENT_LIMIT", "Le dossier atteint la limite de 20 fichiers.", "file")
        document_id = db.execute(
            """INSERT INTO equivalence_document
               (request_id, document_type, storage_key, original_name, format, mime_type, size_bytes, sha256, page_count)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id""",
            (request_id, kind, uuid4().hex, upload.original_name, upload.format,
             upload.mime_type, upload.size_bytes, upload.sha256, page_count),
        ).fetchone()["id"]
        key = storage.store(upload, document_id, 1)
        db.execute("UPDATE equivalence_document SET storage_key = %s WHERE id = %s", (key, document_id))
        if replace_id is not None:
            db.execute("UPDATE equivalence_document SET superseded_at = statement_timestamp() WHERE id = %s",
                       (replace_id,))
        _advance(db, request_id)
        detail = get_detail(db, candidate_id, request_id)
        committing = True
        db.commit()
        return detail
    except BaseException as error:
        if key is not None and not (committing and (db.closed or isinstance(error, (OperationalError, InterfaceError)))):
            _remove_uncommitted(storage, key)
        if isinstance(error, OSError):
            raise AppError("EQUIVALENCE_STORAGE_UNAVAILABLE", "Le stockage des pièces est indisponible.", 503) from None
        raise
    finally:
        try:
            storage.discard(upload)
        except OSError:
            _logger.warning("Could not remove a staged equivalence upload")


def _public_subject(row: dict) -> CandidateSubject:
    return CandidateSubject.model_validate({key: value for key, value in row.items() if key != "evidence"})


def _subject_data(subject: CandidateSubject, *, editable_only: bool = False) -> dict:
    excluded = {"subject_id", "origin", "extraction_confidence"}
    if not editable_only:
        excluded.add("sources")
    return subject.model_dump(exclude=excluded)


def _validate_subject(data: dict, subject_id: int, origin: str) -> CandidateSubject:
    try:
        subject = CandidateSubject.model_validate({**data, "subject_id": subject_id, "origin": origin})
        _validate_text([subject.name, *subject.keywords, *filter(None, (subject.language, subject.level, subject.description))],
                       "subject")
        # JSONB and the matching contract should never receive non-finite values.
        json.dumps(subject.model_dump(), allow_nan=False)
        return subject
    except ValidationError as error:
        details = [
            {"field": ".".join(map(str, issue["loc"])) or "subject", "reason": issue["msg"]}
            for issue in error.errors(include_input=False, include_context=False)
        ]
        raise AppError("EQUIVALENCE_INVALID_SUBJECT", "Vérifiez les données de la matière.", 422, details) from None
    except ValueError:
        raise _invalid("EQUIVALENCE_INVALID_SUBJECT", "Un nombre est invalide.", "subject") from None


def _validate_sources(db: Connection, request_id: int, sources: list[SubjectSource]) -> None:
    if not sources:
        return
    documents = {
        row["id"]: row for row in db.execute(
            """SELECT id, format, page_count, document_type, superseded_at FROM equivalence_document
               WHERE request_id = %s AND id = ANY(%s)""",
            (request_id, list({source.document_id for source in sources})),
        ).fetchall()
    }
    seen = set()
    for source in sources:
        document = documents.get(source.document_id)
        if document is None:
            raise _not_found()
        location = (source.document_id, source.page_number)
        if document["superseded_at"] or source.document_type != document["document_type"]:
            raise _invalid("EQUIVALENCE_INVALID_SOURCE", "Choisissez une pièce active du dossier.", "sources")
        if source.page_number is not None and (
            document["format"] != "pdf" or source.page_number > (document["page_count"] or 0)
        ):
            raise _invalid("EQUIVALENCE_INVALID_PAGE", "Le numéro de page est invalide.", "sources")
        if location in seen:
            raise _invalid("EQUIVALENCE_DUPLICATE_SOURCE", "Cette référence est déjà présente.", "sources")
        seen.add(location)


def _write_sources(db: Connection, request_id: int, subject: CandidateSubject, evidence: dict) -> None:
    db.execute("DELETE FROM equivalence_subject_source WHERE request_id = %s AND subject_id = %s",
               (request_id, subject.subject_id))
    for source in subject.sources:
        snippets = evidence.get((source.document_id, source.page_number))
        db.execute(
            """INSERT INTO equivalence_subject_source (request_id, subject_id, document_id, page_number, evidence)
               VALUES (%s, %s, %s, %s, %s)""",
            (request_id, subject.subject_id, source.document_id, source.page_number, Jsonb(snippets) if snippets else None),
        )


def _add_subject(db: Connection, request_id: int, data: dict, origin: str, evidence: dict) -> None:
    subject_id = db.execute(
        "INSERT INTO equivalence_subject (request_id, attributes, origin) VALUES (%s, '{}', %s) RETURNING id",
        (request_id, origin),
    ).fetchone()["id"]
    subject = _validate_subject(data, subject_id, origin)
    _validate_sources(db, request_id, subject.sources)
    db.execute("UPDATE equivalence_subject SET attributes = %s WHERE id = %s", (Jsonb(_subject_data(subject)), subject_id))
    _write_sources(db, request_id, subject, evidence)


def modify_subject(db: Connection, candidate_id: int, request_id: int, expected: int,
                   *, changes: dict | None, subject_id: int | None = None) -> dict:
    get_owned_dossier(db, candidate_id, request_id, expected=expected)
    subjects = _subject_rows(db, request_id)
    if subject_id is None:
        if len(subjects) >= MAX_SUBJECTS:
            raise _invalid("EQUIVALENCE_SUBJECT_LIMIT", "Le dossier atteint la limite de 300 matières.", "subjects")
        assert changes is not None
        _add_subject(db, request_id, changes, "manual", {})
    else:
        row = next((subject for subject in subjects if subject["subject_id"] == subject_id), None)
        if row is None:
            raise _not_found()
        if changes is None:
            db.execute("DELETE FROM equivalence_subject WHERE request_id = %s AND id = %s", (request_id, subject_id))
        else:
            before = _public_subject(row)
            previous = _subject_data(before, editable_only=True)
            subject = _validate_subject({**previous, **changes}, subject_id,
                                        "manual" if before.origin == "manual" else "corrected")
            updated = _subject_data(subject, editable_only=True)
            if previous == updated:
                return get_detail(db, candidate_id, request_id)
            if "sources" in changes:
                _validate_sources(db, request_id, subject.sources)
                evidence = {(item["document_id"], item["page_number"]): item["snippets"] for item in row["evidence"]}
                _write_sources(db, request_id, subject, evidence)
            db.execute("UPDATE equivalence_subject SET attributes = %s, origin = %s WHERE request_id = %s AND id = %s",
                       (Jsonb(_subject_data(subject)), subject.origin, request_id, subject_id))
    _advance(db, request_id)
    return get_detail(db, candidate_id, request_id)


def _matching_input(request: dict, subjects: list[dict]) -> EquivalenceInput:
    return EquivalenceInput(
        request_id=request["id"], request_version=request["request_version"],
        target_program_code=request["target_program_code"], candidate_background=request["candidate_background"],
        target_year=request["target_year"], target_track=request["target_track"],
        subjects=[_public_subject(subject) for subject in subjects],
    )


def confirm_review(db: Connection, candidate_id: int, request_id: int, expected: int) -> dict:
    request = get_owned_dossier(db, candidate_id, request_id, expected=expected)
    if request["confirmed_version"] != expected:
        _program_id(db, request["target_program_code"])
        subjects = _subject_rows(db, request_id)
        if not subjects:
            raise _invalid("EQUIVALENCE_SUBJECT_REQUIRED", "Ajoutez au moins une matière avant de confirmer.", "subjects")
        matching_input = _matching_input(request, subjects)
        locations = {
            (source.document_id, source.page_number): source
            for subject in matching_input.subjects for source in subject.sources
        }
        _validate_sources(db, request_id, list(locations.values()))
        db.execute(
            """UPDATE equivalence_request SET confirmed_version = request_version,
               confirmed_at = statement_timestamp(), updated_at = statement_timestamp() WHERE id = %s""",
            (request_id,),
        )
    return get_detail(db, candidate_id, request_id)


def get_confirmed_equivalence_input(db: Connection, *, candidate_id: int, request_id: int) -> EquivalenceInput:
    request = get_owned_dossier(db, candidate_id, request_id, share=True)
    if request["confirmed_version"] != request["request_version"]:
        raise AppError("EQUIVALENCE_REVIEW_REQUIRED", "Confirmez les données relues avant de continuer.", 409)
    return _matching_input(request, _subject_rows(db, request_id))


def extract_document(db: Connection, settings: Settings, candidate_id: int,
                     request_id: int, document_id: int, expected: int) -> dict:
    request = get_owned_dossier(db, candidate_id, request_id)
    document = _document(db, request_id, document_id)
    if request["request_version"] != expected or document["superseded_at"] is not None:
        raise _conflict()
    if document["academic_status"] in {"extracted", "partial", "skipped"}:
        return get_detail(db, candidate_id, request_id)
    path = storage_for(settings).path(document["storage_key"])
    db.rollback()
    with _processing_slot():
        model = OllamaChatModel(settings) if settings.equivalence_ollama_url else None
        result = extract_academics(path, document["document_type"], model)
    current = get_owned_dossier(db, candidate_id, request_id, expected=expected)
    latest = _document(db, request_id, document_id)
    if (latest["extracted_at"] != document["extracted_at"] or latest["superseded_at"] is not None
            or current["confirmed_at"] != request["confirmed_at"]):
        raise _conflict()
    existing = db.execute("SELECT count(*) AS total FROM equivalence_subject WHERE request_id = %s",
                          (request_id,)).fetchone()["total"]
    remaining = MAX_SUBJECTS - existing
    diagnostics = list(result.diagnostics)
    status = result.academic_status
    if len(result.subjects) > remaining:
        status = "partial" if remaining else "failed"
        diagnostics.append({"code": "subject_limit"})
    for suggestion in result.subjects[:remaining]:
        page = suggestion.page_number if suggestion.page_number and latest["page_count"] else None
        source = SubjectSource(document_id=document_id, document_type=document["document_type"], page_number=page)
        _add_subject(db, request_id, {**suggestion.attributes, "sources": [source.model_dump()]}, "extracted",
                     {(document_id, page): suggestion.snippets})
    db.execute(
        """UPDATE equivalence_document SET parse_status = %s, academic_status = %s, diagnostics = %s,
           parse_evidence = %s, extracted_at = statement_timestamp() WHERE id = %s""",
        (result.parse_status, status, Jsonb(diagnostics), Jsonb(result.blocks), document_id),
    )
    if result.subjects and remaining:
        _advance(db, request_id)
    return get_detail(db, candidate_id, request_id)
