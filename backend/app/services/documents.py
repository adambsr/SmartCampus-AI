"""SA-41/SA-42: administration of the official documents used by the RAG.

Administrators upload PDF/DOCX files, edit their details, add new versions, publish
and withdraw them. Withdrawing keeps the document and its history so that the
synchronisation tasks (SA-48 to SA-50) can remove it from the vector index.
"""
from pathlib import Path
from typing import Any, BinaryIO
from uuid import uuid4

from psycopg import Connection

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.document import DocumentCreate, DocumentUpdate
from app.services.document_storage import LocalDocumentStorage, StoredUpload

_SELECT = """
    SELECT d.id, d.external_id, d.title, d.document_type::text AS document_type,
           d.format::text AS format, i.code AS institution, p.code AS program_code,
           d.language, d.academic_year, d.version,
           d.publication_status::text AS publication_status, d.status::text AS processing_status,
           d.source_url, d.published_at, d.updated_at, d.created_at, d.created_by, d.updated_by,
           d.published_by, d.withdrawn_at, d.withdrawn_by,
           json_build_object(
               'indexed_passages', (SELECT count(*) FROM document_chunk ch WHERE ch.document_id = d.id),
               'latest_job', (SELECT row_to_json(job) FROM (
                   SELECT j.*, c.change_type::text AS change_type
                   FROM document_index_job j JOIN document_change c ON c.id = j.change_id
                   WHERE j.document_id = d.id ORDER BY j.id DESC LIMIT 1
               ) job)
           ) AS indexing,
           EXISTS (SELECT 1 FROM source_document_file f WHERE f.document_id = d.id) AS has_file
    FROM source_document d
    JOIN institution i ON i.id = d.institution_id
    LEFT JOIN program p ON p.id = d.program_id
"""
_FILES = """
    SELECT version, original_name, mime_type, size_bytes, sha256, uploaded_at, uploaded_by
    FROM source_document_file WHERE document_id = %s ORDER BY version DESC
"""


def storage_for(settings: Settings) -> LocalDocumentStorage:
    return LocalDocumentStorage(settings.document_storage_dir, settings.document_max_upload_mb * 1024 * 1024)


def _not_found() -> AppError:
    return AppError("DOCUMENT_NOT_FOUND", "The document was not found.", 404)


def _invalid(field: str, reason: str, message: str) -> AppError:
    return AppError("INVALID_DOCUMENT", message, 422, [{"field": field, "reason": reason}])


def _institution_id(conn: Connection, code: str) -> int:
    row = conn.execute("SELECT id FROM institution WHERE code = upper(%s)", (code,)).fetchone()
    if row is None:
        raise _invalid("institution", "unknown_institution", "The institution is unknown.")
    return row["id"]


def _program_id(conn: Connection, code: str | None, institution_id: int) -> int | None:
    if code is None:
        return None
    row = conn.execute("SELECT id, institution_id FROM program WHERE code = upper(%s)", (code,)).fetchone()
    if row is None:
        raise _invalid("program_code", "unknown_program", "The program is unknown.")
    if row["institution_id"] != institution_id:
        raise _invalid("program_code", "other_institution",
                       "The program belongs to another institution.")
    return row["id"]


def _locked(conn: Connection, document_id: int) -> dict[str, Any]:
    row = conn.execute(
        "SELECT id, institution_id, version, format::text AS format, checksum,"
        " publication_status::text AS publication_status,"
        " EXISTS (SELECT 1 FROM source_document_file f WHERE f.document_id = source_document.id) AS has_file,"
        " content IS NOT NULL AS has_content"
        " FROM source_document WHERE id = %s FOR UPDATE",
        (document_id,),
    ).fetchone()
    if row is None:
        raise _not_found()
    return row


def get_document(conn: Connection, document_id: int) -> dict[str, Any]:
    row = conn.execute(_SELECT + " WHERE d.id = %s", (document_id,)).fetchone()
    if row is None:
        raise _not_found()
    return {**row, "files": conn.execute(_FILES, (document_id,)).fetchall()}


def list_documents(
    conn: Connection, *, publication_status: str | None, institution: str | None,
    document_type: str | None, program_code: str | None, q: str | None, limit: int, offset: int,
) -> dict[str, Any]:
    where, params = [], []
    if publication_status:
        where.append("d.publication_status = %s::publication_status")
        params.append(publication_status)
    if institution:
        where.append("i.code = upper(%s)")
        params.append(institution)
    if document_type:
        where.append("d.document_type = %s::document_type")
        params.append(document_type)
    if program_code:
        where.append("p.code = upper(%s)")
        params.append(program_code)
    if q:
        where.append("(d.title ILIKE %s OR d.external_id ILIKE %s)")
        params += [f"%{q}%"] * 2
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    total = conn.execute(
        "SELECT count(*) AS total FROM source_document d JOIN institution i ON i.id = d.institution_id"
        " LEFT JOIN program p ON p.id = d.program_id" + clause, params,
    ).fetchone()["total"]
    items = conn.execute(
        _SELECT + clause + " ORDER BY d.updated_at DESC, d.id DESC LIMIT %s OFFSET %s",
        [*params, limit, offset],
    ).fetchall()
    return {"total": total, "items": items}


def _save_file(conn: Connection, storage: LocalDocumentStorage, upload: StoredUpload,
               document_id: int, version: int, actor_id: int) -> str:
    key = storage.store(upload, document_id, version)
    try:
        conn.execute(
            "INSERT INTO source_document_file (document_id, version, storage_key, original_name,"
            " mime_type, size_bytes, sha256, uploaded_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (document_id, version, key, upload.original_name, upload.mime_type,
             upload.size_bytes, upload.sha256, actor_id),
        )
    except BaseException:
        storage.delete(key)
        raise
    return key


def create_document(conn: Connection, storage: LocalDocumentStorage, *, actor_id: int,
                    data: DocumentCreate, stream: BinaryIO, filename: str | None) -> dict[str, Any]:
    upload = storage.receive(stream, filename)
    key = None
    try:
        with conn.transaction():
            institution_id = _institution_id(conn, data.institution)
            program_id = _program_id(conn, data.program_code, institution_id)
            document_id = conn.execute(
                "INSERT INTO source_document (external_id, institution_id, program_id, title,"
                " document_type, format, language, academic_year, checksum, version,"
                " publication_status, created_by, updated_by)"
                " VALUES (%s, %s, %s, %s, %s::document_type, %s::document_format, %s, %s, %s, 1,"
                " 'draft', %s, %s) RETURNING id",
                (f"upload-{uuid4().hex[:16]}", institution_id, program_id, data.title,
                 data.document_type, upload.format, data.language, data.academic_year,
                 upload.sha256, actor_id, actor_id),
            ).fetchone()["id"]
            key = _save_file(conn, storage, upload, document_id, 1, actor_id)
    except BaseException:
        storage.discard(upload)
        if key:
            storage.delete(key)
        raise
    return get_document(conn, document_id)


def update_document(conn: Connection, *, actor_id: int, document_id: int,
                    changes: DocumentUpdate) -> dict[str, Any]:
    fields = changes.model_dump(exclude_unset=True)
    with conn.transaction():
        current = _locked(conn, document_id)
        sets, params = [], []
        if "program_code" in fields:
            sets.append("program_id = %s")
            params.append(_program_id(conn, fields.pop("program_code"), current["institution_id"]))
        casts = {"document_type": "::document_type"}
        for name, value in fields.items():
            sets.append(f"{name} = %s{casts.get(name, '')}")
            params.append(value)
        conn.execute(
            f"UPDATE source_document SET {', '.join(sets)}, updated_by = %s, updated_at = now()"
            " WHERE id = %s",
            [*params, actor_id, document_id],
        )
    return get_document(conn, document_id)


def add_version(conn: Connection, storage: LocalDocumentStorage, *, actor_id: int,
                document_id: int, stream: BinaryIO, filename: str | None) -> dict[str, Any]:
    upload = storage.receive(stream, filename)
    key = None
    try:
        with conn.transaction():
            current = _locked(conn, document_id)
            if current["publication_status"] == "withdrawn":
                raise AppError("DOCUMENT_WITHDRAWN",
                               "Publish the document again before adding a version.", 409)
            if current["checksum"] == upload.sha256:
                raise AppError("DOCUMENT_UNCHANGED",
                               "This file is identical to the current version.", 409)
            version = current["version"] + 1
            # The text of the old version no longer applies: extraction (SA-44/49) runs again.
            conn.execute(
                "UPDATE source_document SET version = %s, format = %s::document_format, checksum = %s,"
                " content = NULL, content_path = NULL, updated_by = %s, updated_at = now()"
                " WHERE id = %s",
                (version, upload.format, upload.sha256, actor_id, document_id),
            )
            key = _save_file(conn, storage, upload, document_id, version, actor_id)
    except BaseException:
        storage.discard(upload)
        if key:
            storage.delete(key)
        raise
    return get_document(conn, document_id)


def publish(conn: Connection, *, actor_id: int, document_id: int) -> dict[str, Any]:
    with conn.transaction():
        current = _locked(conn, document_id)
        if current["publication_status"] == "published":
            raise AppError("DOCUMENT_ALREADY_PUBLISHED", "The document is already published.", 409)
        if not (current["has_file"] or current["has_content"]):
            raise AppError("DOCUMENT_EMPTY", "The document has no file or content to publish.", 409)
        conn.execute(
            "UPDATE source_document SET publication_status = 'published', published_at = now(),"
            " published_by = %s, withdrawn_at = NULL, withdrawn_by = NULL, updated_by = %s,"
            " updated_at = now() WHERE id = %s",
            (actor_id, actor_id, document_id),
        )
    return get_document(conn, document_id)


def withdraw(conn: Connection, *, actor_id: int, document_id: int) -> dict[str, Any]:
    with conn.transaction():
        current = _locked(conn, document_id)
        if current["publication_status"] == "withdrawn":
            raise AppError("DOCUMENT_ALREADY_WITHDRAWN", "The document is already withdrawn.", 409)
        conn.execute(
            "UPDATE source_document SET publication_status = 'withdrawn', withdrawn_at = now(),"
            " withdrawn_by = %s, updated_by = %s, updated_at = now() WHERE id = %s",
            (actor_id, actor_id, document_id),
        )
    return get_document(conn, document_id)


def file_for_download(conn: Connection, storage: LocalDocumentStorage, *, document_id: int,
                      version: int | None) -> tuple[Path, str, str]:
    query = ("SELECT storage_key, original_name, mime_type FROM source_document_file"
             " WHERE document_id = %s")
    params: list[Any] = [document_id]
    if version is None:
        query += " ORDER BY version DESC LIMIT 1"
    else:
        query += " AND version = %s"
        params.append(version)
    row = conn.execute(query, params).fetchone()
    if row is None:
        raise AppError("DOCUMENT_FILE_NOT_FOUND", "The document file was not found.", 404)
    path = storage.path(row["storage_key"])
    if not path.is_file():
        raise AppError("DOCUMENT_FILE_MISSING", "The stored file is missing from the server.", 410)
    return path, row["original_name"], row["mime_type"]


def list_changes(conn: Connection, document_id: int) -> dict[str, Any]:
    """SA-48: change history of a document, newest first (kept even after deletion)."""
    rows = conn.execute(
        "SELECT id, change_type::text AS change_type, document_version, previous_version,"
        " publication_status::text AS publication_status, document_status::text AS processing_status,"
        " changed_fields, changed_by, changed_at"
        " FROM document_change WHERE document_id = %s ORDER BY id DESC",
        (document_id,),
    ).fetchall()
    if not rows:
        raise _not_found()
    return {"document_id": document_id, "items": rows}
