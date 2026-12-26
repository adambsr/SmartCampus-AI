"""Candidate-owned interview start, retrieval, and answer endpoints."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Response, status
from psycopg import Connection

from app.api.v1.dependencies import private_response, require_candidate
from app.db.session import get_db
from app.schemas.error import ErrorResponse
from app.schemas.interview import InterviewAnswerRequest, InterviewState
from app.services import interviews

router = APIRouter(
    prefix="/candidates/me/applications/{application_id}/interview",
    dependencies=[Depends(private_response)],
    responses={
        401: {"model": ErrorResponse, "description": "Account authentication required"},
        403: {"model": ErrorResponse, "description": "Candidate access required"},
        404: {"model": ErrorResponse, "description": "Owned application or interview not found"},
    },
)
ApplicationId = Annotated[int, Path(ge=1, le=2**63 - 1)]
CONFLICT = {409: {"model": ErrorResponse, "description": "Interview eligibility, bank, or turn conflict"}}


@router.post("", status_code=status.HTTP_201_CREATED, response_model=InterviewState,
             responses={200: {"model": InterviewState, "description": "Existing interview resumed"}, **CONFLICT})
def start_or_resume(
    application_id: ApplicationId,
    response: Response,
    account: dict = Depends(require_candidate),
    db: Connection = Depends(get_db),
) -> InterviewState:
    state, created = interviews.start_or_resume(db, actor=account, application_id=application_id)
    db.commit()
    if created:
        response.status_code = status.HTTP_201_CREATED
    else:
        response.status_code = status.HTTP_200_OK
    return state


@router.get("", response_model=InterviewState, responses=CONFLICT)
def get_current(
    application_id: ApplicationId,
    account: dict = Depends(require_candidate),
    db: Connection = Depends(get_db),
) -> InterviewState:
    return interviews.get_current(db, actor=account, application_id=application_id)


@router.post("/answers", response_model=InterviewState, responses=CONFLICT)
def submit_answer(
    application_id: ApplicationId,
    request: InterviewAnswerRequest,
    account: dict = Depends(require_candidate),
    db: Connection = Depends(get_db),
) -> InterviewState:
    state = interviews.submit_answer(db, actor=account, application_id=application_id, request=request)
    db.commit()
    return state

