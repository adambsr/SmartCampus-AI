"""Administrator-only equivalence review."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query
from fastapi.security import HTTPAuthorizationCredentials
from psycopg import Connection

from app.api.v1.dependencies import account_bearer, authenticate_account, private_response, require_admin
from app.db.session import get_db
from app.schemas.equivalence_report import AdminReportDetail, AdminReportList, ReportDecisionCreate, ReviewStatus
from app.schemas.error import ErrorResponse
from app.services import equivalence_reports as reports

router = APIRouter(
    prefix="/admin/equivalence-reports",
    dependencies=[Depends(private_response)],
    responses={
        401: {"model": ErrorResponse, "description": "Account authentication required"},
        403: {"model": ErrorResponse, "description": "Administrator account required"},
    },
)
Actor = Annotated[dict, Depends(require_admin)]
Database = Annotated[Connection, Depends(get_db)]
ReportId = Annotated[int, Path(ge=1, le=2**63 - 1)]


def require_admin_for_decision(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(account_bearer)],
    db: Database,
) -> dict:
    return require_admin(authenticate_account(credentials, db, lock=True))


@router.get("", response_model=AdminReportList)
def list_reports(actor: Actor, db: Database, review_status: ReviewStatus = "pending_review",
                 include_stale: bool = False, limit: int = Query(20, ge=1, le=100),
                 offset: int = Query(0, ge=0, le=2**31 - 1)):
    return reports.list_admin(db, limit, offset, review_status, include_stale)


@router.get("/{report_id}", response_model=AdminReportDetail)
def report_detail(report_id: ReportId, actor: Actor, db: Database):
    return reports.get_report(db, report_id)


@router.post("/{report_id}/decision", response_model=AdminReportDetail, max_body_size=32 * 1024,
             responses={409: {"model": ErrorResponse, "description": "Report already decided or stale"}})
def decide_report(report_id: ReportId, body: ReportDecisionCreate,
                  actor: Annotated[dict, Depends(require_admin_for_decision)], db: Database):
    report = AdminReportDetail.model_validate(reports.decide(db, actor["id"], report_id, body))
    db.commit()
    return report
