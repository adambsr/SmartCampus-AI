"""SA-80 staff operations and candidate-safe evaluation reports."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Path, Query, Response, status
from psycopg import Connection

from app.api.v1.dependencies import private_response, require_admin, require_candidate, require_interviewer
from app.core.config import get_settings
from app.db.session import get_db
from app.schemas.error import ErrorResponse
from app.schemas.interview_evaluation import CandidateInterviewEvaluation, EvaluationList, StaffEvaluation
from app.services import interview_evaluations

ApplicationId = Annotated[int, Path(ge=1, le=2**63 - 1)]
EvaluationId = Annotated[UUID, Path()]
CONFLICT = {409: {"model": ErrorResponse, "description": "Interview or evaluation state conflict"}}
AUTH_ERRORS = {
    401: {"model": ErrorResponse, "description": "Account authentication required"},
    403: {"model": ErrorResponse, "description": "Staff or candidate access required"},
    404: {"model": ErrorResponse, "description": "Authorized interview or report not found"},
}

interviewer_router = APIRouter(
    prefix="/interviewers/me/applications/{application_id}/interview-evaluations",
    dependencies=[Depends(private_response)], responses=AUTH_ERRORS,
)
admin_router = APIRouter(prefix="/admin", dependencies=[Depends(private_response)], responses=AUTH_ERRORS)
candidate_router = APIRouter(
    prefix="/candidates/me/applications/{application_id}/interview-evaluation",
    dependencies=[Depends(private_response)], responses=AUTH_ERRORS,
)


@interviewer_router.post("", response_model=StaffEvaluation, status_code=status.HTTP_202_ACCEPTED,
                         responses=CONFLICT, summary="Request an evaluation of an assigned completed interview")
def request_for_interviewer(
    application_id: ApplicationId, response: Response,
    actor: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    report, created = interview_evaluations.request_evaluation(
        db, actor=actor, application_id=application_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED if created else (
        status.HTTP_202_ACCEPTED if report.status in {"pending", "running"} else status.HTTP_200_OK
    )
    return report


@interviewer_router.get("", response_model=StaffEvaluation, responses=CONFLICT,
                        summary="Read the latest assigned interview evaluation")
def latest_for_interviewer(
    application_id: ApplicationId, actor: dict = Depends(require_interviewer),
    db: Connection = Depends(get_db),
) -> StaffEvaluation:
    return interview_evaluations.get_latest_for_staff(db, actor=actor, application_id=application_id)


@admin_router.post("/applications/{application_id}/interview-evaluations", response_model=StaffEvaluation,
                   status_code=status.HTTP_202_ACCEPTED, responses=CONFLICT,
                   summary="Request an evaluation of a completed interview")
def request_for_admin(
    application_id: ApplicationId, response: Response, actor: dict = Depends(require_admin),
    db: Connection = Depends(get_db),
) -> StaffEvaluation:
    report, created = interview_evaluations.request_evaluation(
        db, actor=actor, application_id=application_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED if created or report.status in {"pending", "running"} else status.HTTP_200_OK
    return report


@admin_router.get("/interview-evaluations", response_model=EvaluationList,
                  summary="List interview evaluations across institutions")
def list_evaluations(
    evaluation_status: Literal["pending", "running", "completed", "failed"] | None = Query(None, alias="status"),
    limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
    _actor: dict = Depends(require_admin), db: Connection = Depends(get_db),
) -> EvaluationList:
    return interview_evaluations.list_admin(db, status=evaluation_status, limit=limit, offset=offset)


@admin_router.get("/interview-evaluations/{evaluation_id}", response_model=StaffEvaluation,
                  summary="Read a detailed interview evaluation")
def get_evaluation(
    evaluation_id: EvaluationId, actor: dict = Depends(require_admin), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    return interview_evaluations.get_for_staff(db, actor=actor, evaluation_id=evaluation_id)


@admin_router.post("/interview-evaluations/{evaluation_id}/retry", response_model=StaffEvaluation,
                   status_code=status.HTTP_202_ACCEPTED, responses=CONFLICT,
                   summary="Retry a failed evaluation as a new generation")
def retry_evaluation(
    evaluation_id: EvaluationId, response: Response, actor: dict = Depends(require_admin),
    db: Connection = Depends(get_db),
) -> StaffEvaluation:
    report, _created = interview_evaluations.retry_failed(
        db, actor=actor, evaluation_id=evaluation_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED
    return report


@admin_router.post("/interview-evaluations/{evaluation_id}/regenerate", response_model=StaffEvaluation,
                   status_code=status.HTTP_202_ACCEPTED, responses=CONFLICT,
                   summary="Regenerate a completed evaluation as a new generation")
def regenerate_evaluation(
    evaluation_id: EvaluationId, response: Response, actor: dict = Depends(require_admin),
    db: Connection = Depends(get_db),
) -> StaffEvaluation:
    report, _created = interview_evaluations.regenerate(
        db, actor=actor, evaluation_id=evaluation_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED
    return report


@admin_router.post("/interview-evaluations/{evaluation_id}/review", response_model=StaffEvaluation,
                   responses=CONFLICT, summary="Record that an authorized staff member reviewed the report")
def review_evaluation(
    evaluation_id: EvaluationId, actor: dict = Depends(require_admin), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    report = interview_evaluations.mark_reviewed(db, actor=actor, evaluation_id=evaluation_id)
    db.commit()
    return report


@candidate_router.get("", response_model=CandidateInterviewEvaluation,
                      summary="Read the candidate-safe interview evaluation")
def candidate_report(
    application_id: ApplicationId, actor: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> CandidateInterviewEvaluation:
    return interview_evaluations.get_candidate_report(db, actor=actor, application_id=application_id)


@interviewer_router.post("/{evaluation_id}/review", response_model=StaffEvaluation,
                         responses=CONFLICT, summary="Record an interviewer review acknowledgment")
def review_for_interviewer(
    application_id: ApplicationId, evaluation_id: EvaluationId,
    actor: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    current = interview_evaluations.get_for_staff(db, actor=actor, evaluation_id=evaluation_id)
    if current.application_id != application_id:
        from app.core.errors import AppError
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    report = interview_evaluations.mark_reviewed(db, actor=actor, evaluation_id=evaluation_id)
    db.commit()
    return report


@interviewer_router.post("/{evaluation_id}/retry", response_model=StaffEvaluation,
                         status_code=status.HTTP_202_ACCEPTED, responses=CONFLICT)
def retry_for_interviewer(
    application_id: ApplicationId, evaluation_id: EvaluationId, response: Response,
    actor: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    current = interview_evaluations.get_for_staff(db, actor=actor, evaluation_id=evaluation_id)
    if current.application_id != application_id:
        from app.core.errors import AppError
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    report, _created = interview_evaluations.retry_failed(
        db, actor=actor, evaluation_id=evaluation_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED
    return report


@interviewer_router.post("/{evaluation_id}/regenerate", response_model=StaffEvaluation,
                         status_code=status.HTTP_202_ACCEPTED, responses=CONFLICT)
def regenerate_for_interviewer(
    application_id: ApplicationId, evaluation_id: EvaluationId, response: Response,
    actor: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> StaffEvaluation:
    current = interview_evaluations.get_for_staff(db, actor=actor, evaluation_id=evaluation_id)
    if current.application_id != application_id:
        from app.core.errors import AppError
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    report, _created = interview_evaluations.regenerate(
        db, actor=actor, evaluation_id=evaluation_id, settings=get_settings(),
    )
    db.commit()
    response.status_code = status.HTTP_202_ACCEPTED
    return report
