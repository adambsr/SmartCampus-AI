"""SA-41: administrators manage the official documents used by the AI agent."""
from typing import Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse
from psycopg import Connection
from pydantic import ValidationError

from app.api.v1.dependencies import require_admin
from app.core.config import get_settings
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db
from app.schemas.document import (
    DocumentChangeList, DocumentCreate, DocumentDetail, DocumentList, DocumentType, DocumentUpdate,
    IndexJobList, IndexRetry,
)
from app.schemas.error import ErrorResponse
from app.services import document_indexing
from app.services import documents as service

router = APIRouter(prefix="/admin/documents", responses=ERROR_RESPONSES)
ADMIN_ERRORS = {
    401: {"model": ErrorResponse, "description": "Account authentication required"},
    403: {"model": ErrorResponse, "description": "Administrator role required"},
    404: {"model": ErrorResponse, "description": "Document not found"},
}
WRITE_ERRORS = {**ADMIN_ERRORS, 409: {"model": ErrorResponse, "description": "Document state conflict"}}
UPLOAD_ERRORS = {**WRITE_ERRORS, 413: {"model": ErrorResponse, "description": "File too large"}}


def _storage():
    return service.storage_for(get_settings())


@router.get("", response_model=DocumentList, responses=ADMIN_ERRORS, summary="List official documents")
def list_documents(
    publication_status: Literal["draft", "published", "withdrawn"] | None = Query(None),
    institution: str | None = Query(None, description="IIT or ISB"),
    document_type: DocumentType | None = Query(None),
    program_code: str | None = Query(None),
    q: str | None = Query(None, min_length=2, description="Part of the title or external id"),
    limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0),
    _: dict = Depends(require_admin), db: Connection = Depends(get_db),
):
    return service.list_documents(db, publication_status=publication_status, institution=institution,
                                  document_type=document_type, program_code=program_code, q=q,
                                  limit=limit, offset=offset)


@router.post("", response_model=DocumentDetail, status_code=201, responses=UPLOAD_ERRORS,
             summary="Upload a new official document (saved as a draft)")
def create_document(
    file: UploadFile = File(..., description="PDF or DOCX"),
    title: str = Form(...),
    document_type: str = Form(..., description="Category, e.g. tuition_fees or regulation"),
    institution: str = Form(..., description="IIT or ISB"),
    program_code: str | None = Form(None),
    language: str | None = Form(None),
    academic_year: str | None = Form(None, description="e.g. 2026-2027"),
    admin: dict = Depends(require_admin), db: Connection = Depends(get_db),
):
    try:
        data = DocumentCreate(title=title, document_type=document_type, institution=institution,
                              program_code=program_code or None, language=language or None,
                              academic_year=academic_year or None)
    except ValidationError as exc:
        raise RequestValidationError(
            [{**e, "loc": ("body", *e["loc"])} for e in exc.errors(include_url=False, include_context=False)]
        ) from None
    return service.create_document(db, _storage(), actor_id=admin["id"], data=data,
                                   stream=file.file, filename=file.filename)


@router.get("/{document_id}", response_model=DocumentDetail, responses=ADMIN_ERRORS,
            summary="One document with its version history")
def get_document(document_id: int, _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.get_document(db, document_id)


@router.get("/{document_id}/changes", response_model=DocumentChangeList, responses=ADMIN_ERRORS,
            summary="Change history of a document",
            description="Every creation, edit, new version, publication, withdrawal, archiving and deletion,"
                        " newest first. Still available after the document is deleted.")
def list_changes(document_id: int, _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.list_changes(db, document_id)


@router.get("/{document_id}/index-jobs", response_model=IndexJobList, responses=ADMIN_ERRORS,
            summary="Indexing status of a document",
            description="The latest automatic indexing jobs (pending, running, done or failed), newest first,"
                        " and how many passages of the document are in the vector store.")
def list_index_jobs(document_id: int, limit: int = Query(20, ge=1, le=100),
                    _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return document_indexing.list_jobs(db, document_id, limit=limit)


@router.post("/{document_id}/index-jobs/retry", response_model=IndexRetry, responses=WRITE_ERRORS,
             summary="Retry the failed indexing of a document",
             description="Failed jobs go back to the queue; the indexer processes them once and"
                         " replaces the passages, so a retry never creates duplicates.")
def retry_index_jobs(document_id: int, _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return document_indexing.retry_document(db, document_id)


@router.patch("/{document_id}", response_model=DocumentDetail, responses=WRITE_ERRORS,
              summary="Edit a document's details")
def update_document(document_id: int, body: DocumentUpdate,
                    admin: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.update_document(db, actor_id=admin["id"], document_id=document_id, changes=body)


@router.post("/{document_id}/versions", response_model=DocumentDetail, status_code=201,
             responses=UPLOAD_ERRORS, summary="Upload a new version of the file",
             description="The publication status is kept: a published document is replaced by the new version.")
def add_version(document_id: int, file: UploadFile = File(..., description="PDF or DOCX"),
                admin: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    return service.add_version(db, _storage(), actor_id=admin["id"], document_id=document_id,
                               stream=file.file, filename=file.filename)


@router.post("/{document_id}/publish", response_model=DocumentDetail, responses=WRITE_ERRORS,
             summary="Publish a document so the AI agent may use it")
def publish_document(document_id: int, admin: dict = Depends(require_admin),
                     db: Connection = Depends(get_db)):
    return service.publish(db, actor_id=admin["id"], document_id=document_id)


@router.post("/{document_id}/withdraw", response_model=DocumentDetail, responses=WRITE_ERRORS,
             summary="Withdraw a document from the AI agent's sources",
             description="The document and its history are kept; it can be published again later.")
def withdraw_document(document_id: int, admin: dict = Depends(require_admin),
                      db: Connection = Depends(get_db)):
    return service.withdraw(db, actor_id=admin["id"], document_id=document_id)


@router.get("/{document_id}/file", response_class=FileResponse,
            responses={**ADMIN_ERRORS, 200: {"content": {"application/octet-stream": {}},
                                              "description": "The stored file"}},
            summary="Download the current file or an older version")
def download_file(document_id: int, version: int | None = Query(None, ge=1),
                  _: dict = Depends(require_admin), db: Connection = Depends(get_db)):
    path, name, mime_type = service.file_for_download(db, _storage(), document_id=document_id,
                                                      version=version)
    return FileResponse(path, media_type=mime_type, headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})
