"""SA-70 routes for a candidate's own private academic dossiers."""

from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Path, Query, Response, UploadFile
from fastapi.responses import FileResponse
from psycopg import Connection

from app.api.v1.dependencies import private_response, require_candidate
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.equivalence_dossier import (
    ConfirmReview, DocumentDetail, DocumentKind, DossierCreate, DossierDetail, DossierList, ProgramCode,
    DossierUpdate, SubjectCreate, SubjectUpdate,
)
from app.schemas.equivalence_report import ReportDetail, ReportList, TargetOptions
from app.schemas.error import ErrorResponse
from app.services.document_storage import ALLOWED_TYPES
from app.services import equivalence_dossiers as service
from app.services import equivalence_reports as reports


router = APIRouter(
    prefix="/candidates/me/equivalence-requests",
    dependencies=[Depends(private_response)],
    max_body_size=service.MAX_UPLOAD_BODY,
    responses={
        401: {"model": ErrorResponse, "description": "Account authentication required"},
        403: {"model": ErrorResponse, "description": "Candidate account required"},
    },
)
_WRITE = {409: {"model": ErrorResponse, "description": "Dossier version or document conflict"}}
_STORAGE = {503: {"model": ErrorResponse, "description": "Storage or extraction temporarily unavailable"}}
_UPLOAD = {
    **_WRITE, **_STORAGE, 413: {"model": ErrorResponse, "description": "Upload exceeds the size limit"},
}
_JSON_LIMIT = 128 * 1024
_FILE_CONTENT = {mime: {"schema": {"type": "string", "format": "binary"}} for _, mime in ALLOWED_TYPES.values()}
ResourceId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Version = Annotated[int, Query(ge=1, le=2**31 - 1, description="Current candidate dossier version")]
Actor = Annotated[dict, Depends(require_candidate)]
Database = Annotated[Connection, Depends(get_db)]
Config = Annotated[Settings, Depends(get_settings)]


def _saved(db: Connection, detail: dict) -> DossierDetail:
    response = DossierDetail.model_validate(detail)
    db.commit()
    return response


@router.post("", response_model=DossierDetail, status_code=201, max_body_size=_JSON_LIMIT)
def create_dossier(body: DossierCreate, actor: Actor, db: Database):
    return _saved(db, service.create_dossier(db, actor["id"], body))


@router.get("", response_model=DossierList)
def list_dossiers(actor: Actor, db: Database, limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0)):
    return service.list_dossiers(db, actor["id"], limit, offset)


@router.get("/target-options", response_model=TargetOptions)
def target_options(program_code: Annotated[ProgramCode, Query(pattern=r"^[^\x00]+$")], actor: Actor, db: Database):
    return reports.target_options(db, program_code)


@router.get("/{request_id}", response_model=DossierDetail)
def dossier_detail(request_id: ResourceId, actor: Actor, db: Database):
    return service.get_detail(db, actor["id"], request_id)


@router.patch("/{request_id}", response_model=DossierDetail, responses=_WRITE, max_body_size=_JSON_LIMIT)
def update_dossier(request_id: ResourceId, expected_version: Version, body: DossierUpdate, actor: Actor, db: Database):
    return _saved(db, service.update_dossier(db, actor["id"], request_id, expected_version, body))


@router.post("/{request_id}/documents", response_model=DossierDetail, status_code=201, responses=_UPLOAD,
             form_limits={"max_files": 1, "max_fields": 1, "max_part_size": 128})
def upload_document(request_id: ResourceId, expected_version: Version, actor: Actor, db: Database, settings: Config,
                    file: Annotated[UploadFile, File(description="PDF or DOCX, maximum 10 MiB")],
                    document_type: Annotated[DocumentKind, Form()]):
    return service.upload_document(db, settings, actor["id"], request_id, expected_version,
                                   file.file, file.filename, kind=document_type)


@router.get("/{request_id}/documents/{document_id}", response_model=DocumentDetail)
def document_detail(request_id: ResourceId, document_id: ResourceId, actor: Actor, db: Database):
    return service.get_document(db, actor["id"], request_id, document_id)


@router.get("/{request_id}/documents/{document_id}/file", response_class=FileResponse,
            responses={**_STORAGE, 200: {"content": _FILE_CONTENT, "description": "Private file attachment"}})
def download_document(request_id: ResourceId, document_id: ResourceId, actor: Actor, db: Database, settings: Config):
    path, document = service.file_for_download(db, settings, actor["id"], request_id, document_id)
    return FileResponse(path, media_type=document["mime_type"], headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document['original_name'], safe='')}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@router.post("/{request_id}/documents/{document_id}/replacement", response_model=DossierDetail, responses=_UPLOAD,
             form_limits={"max_files": 1, "max_fields": 0, "max_part_size": 128})
def replace_document(request_id: ResourceId, document_id: ResourceId, expected_version: Version, actor: Actor,
                     db: Database, settings: Config, file: Annotated[UploadFile, File(description="PDF or DOCX")]):
    return service.upload_document(db, settings, actor["id"], request_id, expected_version,
                                   file.file, file.filename, replace_id=document_id)


@router.post("/{request_id}/documents/{document_id}/extract", response_model=DossierDetail, responses={**_WRITE, **_STORAGE})
def extract_document(request_id: ResourceId, document_id: ResourceId, expected_version: Version, actor: Actor,
                     db: Database, settings: Config):
    return _saved(db, service.extract_document(db, settings, actor["id"], request_id, document_id, expected_version))


@router.post("/{request_id}/subjects", response_model=DossierDetail, status_code=201, responses=_WRITE,
             max_body_size=_JSON_LIMIT)
def add_subject(request_id: ResourceId, expected_version: Version, body: SubjectCreate, actor: Actor, db: Database):
    return _saved(db, service.modify_subject(
        db, actor["id"], request_id, expected_version, changes=body.model_dump(),
    ))


@router.patch("/{request_id}/subjects/{subject_id}", response_model=DossierDetail, responses=_WRITE,
              max_body_size=_JSON_LIMIT)
def update_subject(request_id: ResourceId, subject_id: ResourceId, expected_version: Version, body: SubjectUpdate,
                   actor: Actor, db: Database):
    return _saved(db, service.modify_subject(
        db, actor["id"], request_id, expected_version, subject_id=subject_id, changes=body.model_dump(exclude_unset=True),
    ))


@router.delete("/{request_id}/subjects/{subject_id}", response_model=DossierDetail, responses=_WRITE)
def delete_subject(request_id: ResourceId, subject_id: ResourceId, expected_version: Version, actor: Actor, db: Database):
    return _saved(db, service.modify_subject(
        db, actor["id"], request_id, expected_version, subject_id=subject_id, changes=None,
    ))


@router.post("/{request_id}/confirm", response_model=DossierDetail, responses=_WRITE, max_body_size=_JSON_LIMIT)
def confirm_review(request_id: ResourceId, expected_version: Version, body: ConfirmReview, actor: Actor, db: Database):
    return _saved(db, service.confirm_review(db, actor["id"], request_id, expected_version))


_REPORTS = "/{request_id}/reports"
_REPORT_CONFLICT = {409: {"model": ErrorResponse, "description": "Dossier changed or requires confirmation"}}


@router.get(_REPORTS, response_model=ReportList)
def list_reports(request_id: ResourceId, actor: Actor, db: Database,
                 limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0, le=2**31 - 1)):
    return reports.list_candidate(db, actor["id"], request_id, limit, offset)


@router.post(_REPORTS, response_model=ReportDetail, status_code=201, max_body_size=_JSON_LIMIT,
             responses={**_REPORT_CONFLICT, 200: {"model": ReportDetail, "description": "Existing report"}})
def generate_report(request_id: ResourceId, expected_version: Version, response: Response, actor: Actor, db: Database):
    report, created = reports.generate(db, actor["id"], request_id, expected_version)
    detail = ReportDetail.model_validate(report)
    db.commit()
    if not created:
        response.status_code = 200
    return detail


@router.get(_REPORTS + "/{report_id}", response_model=ReportDetail)
def report_detail(request_id: ResourceId, report_id: ResourceId, actor: Actor, db: Database):
    return reports.get_report(db, report_id, request_id=request_id, candidate_id=actor["id"])
