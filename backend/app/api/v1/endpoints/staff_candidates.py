from datetime import date
from typing import Literal
from fastapi import APIRouter, Depends, Query
from psycopg import Connection

from app.api.v1.dependencies import get_current_account, private_response
from app.core.errors import AppError
from app.core.openapi import ERROR_RESPONSES
from app.db.session import get_db
from app.schemas.staff_tracking import TrackingActivity, TrackingList
from app.services import staff_tracking

router = APIRouter(prefix='/staff/candidates', dependencies=[Depends(private_response)], responses=ERROR_RESPONSES)


def require_staff(actor: dict = Depends(get_current_account)):
    if actor['role'] not in {'admin', 'interviewer'}:
        raise AppError('FORBIDDEN', 'Accès professionnel requis.', 403)
    return actor


@router.get('', response_model=TrackingList)
def list_candidates(q: str | None = Query(None, min_length=1, max_length=120), institution: Literal['IIT', 'ISB'] | None = None,
                    program_code: str | None = Query(None, max_length=40),
                    application_status: Literal['draft', 'submitted', 'qcm_pending', 'interview_scheduled', 'accepted', 'waitlisted', 'rejected', 'enrolled', 'abandoned'] | None = None,
                    interview_status: Literal['not_started', 'in_progress', 'completed'] | None = None,
                    appointment_from: date | None = None, appointment_until: date | None = None,
                    limit: int = Query(20, ge=1, le=100), offset: int = Query(0, ge=0),
                    actor: dict = Depends(require_staff), db: Connection = Depends(get_db)):
    if appointment_from and appointment_until and appointment_until < appointment_from:
        raise AppError('VALIDATION_ERROR', 'La fin de période précède son début.', 422)
    return staff_tracking.list_candidates(db, actor=actor, q=q, institution=institution, program_code=program_code,
        application_status=application_status, interview_status=interview_status, appointment_from=appointment_from,
        appointment_until=appointment_until, limit=limit, offset=offset)


@router.get('/{candidate_id}/activity', response_model=TrackingActivity)
def activity(candidate_id: int, actor: dict = Depends(require_staff), db: Connection = Depends(get_db)):
    return staff_tracking.activity(db, actor=actor, candidate_id=candidate_id)
