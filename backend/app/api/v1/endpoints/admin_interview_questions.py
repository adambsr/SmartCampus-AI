"""Administrator access to SA-78 question content and answer keys."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from psycopg import Connection

from app.api.v1.dependencies import private_response, require_admin
from app.db.session import get_db
from app.schemas.error import ErrorResponse
from app.schemas.interview_question import (
    Difficulty,
    ProgramCode,
    QuestionCreate,
    QuestionList,
    QuestionRevision,
    QuestionVersion,
    VersionNumber,
)
from app.services import interview_questions as service

router = APIRouter(
    prefix="/admin/interview-questions",
    dependencies=[Depends(require_admin), Depends(private_response)],
    responses={
        401: {"model": ErrorResponse, "description": "Account authentication required"},
        403: {"model": ErrorResponse, "description": "Administrator role required"},
    },
)


@router.get("", response_model=QuestionList)
def list_questions(
    db: Annotated[Connection, Depends(get_db)],
    program_code: Annotated[ProgramCode | None, Query()] = None,
    difficulty: Annotated[Difficulty | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    return QuestionList(items=service.list_questions(
        db, program_code=program_code, difficulty=difficulty, limit=limit, offset=offset,
    ))


@router.post("", response_model=QuestionVersion, status_code=201)
def create_question(body: QuestionCreate, db: Annotated[Connection, Depends(get_db)]):
    return service.create_question(db, body)


@router.get("/{question_id}", response_model=QuestionVersion)
def get_question(
    question_id: UUID,
    db: Annotated[Connection, Depends(get_db)],
    version: Annotated[VersionNumber | None, Query()] = None,
):
    return service.get_question_version(db, question_id, version)


@router.post("/{question_id}/versions", response_model=QuestionVersion, status_code=201, responses={
    409: {"model": ErrorResponse, "description": "The base version is stale"},
})
def revise_question(question_id: UUID, body: QuestionRevision, db: Annotated[Connection, Depends(get_db)]):
    return service.revise_question(db, question_id, body)
