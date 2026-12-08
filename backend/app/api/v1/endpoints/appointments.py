from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query, Response
from psycopg import Connection

from app.api.v1.dependencies import require_candidate, require_interviewer
from app.db.session import get_db
from app.schemas.appointment import (
    Appointment, AppointmentConfirm, Appointments, AvailableSlots, InterviewerSlot, InterviewerSlots, SlotCreate,
)
from app.schemas.error import ErrorResponse
from app.services import appointments

router = APIRouter(responses={
    401: {"model": ErrorResponse, "description": "Account authentication required"},
    403: {"model": ErrorResponse, "description": "Role denied"},
})
CONFLICT = {409: {"model": ErrorResponse, "description": "Appointment or availability conflict"}}
STAFF_SLOTS = "/interviewers/me/appointment-slots"
CANDIDATE_APPLICATION = "/candidates/me/applications/{application_id}"
ApplicationId = Annotated[int, Path(ge=1, le=2**63 - 1)]
PageSize = Annotated[int, Query(ge=1, le=100)]
PageOffset = Annotated[int, Query(ge=0, le=2**31 - 1)]


@router.post(STAFF_SLOTS, response_model=InterviewerSlot, status_code=201,
             responses={**CONFLICT, 200: {"model": InterviewerSlot, "description": "Existing slot"}})
def create_slot(
    request: SlotCreate, response: Response,
    account: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> dict:
    slot, created = appointments.create_slot(db, actor=account, request=request)
    db.commit()
    if not created:
        response.status_code = 200
    return slot


@router.get(STAFF_SLOTS, response_model=InterviewerSlots)
def interviewer_slots(
    limit: PageSize = 50, offset: PageOffset = 0,
    account: dict = Depends(require_interviewer), db: Connection = Depends(get_db),
) -> dict:
    return appointments.list_interviewer_slots(db, actor=account, limit=limit, offset=offset)


@router.get(CANDIDATE_APPLICATION + "/appointment-slots", response_model=AvailableSlots, responses=CONFLICT)
def available_slots(
    application_id: ApplicationId, limit: PageSize = 50, offset: PageOffset = 0,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    return appointments.list_available_slots(db, actor=account, application_id=application_id, limit=limit, offset=offset)


@router.post(CANDIDATE_APPLICATION + "/appointment", response_model=Appointment, status_code=201,
             responses={**CONFLICT, 200: {"model": Appointment, "description": "Existing appointment"}})
def confirm_appointment(
    application_id: ApplicationId, request: AppointmentConfirm, response: Response,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    appointment, created = appointments.confirm_appointment(db, actor=account, application_id=application_id, request=request)
    db.commit()
    if not created:
        response.status_code = 200
    return appointment


@router.get("/candidates/me/appointments", response_model=Appointments)
def candidate_appointments(
    limit: PageSize = 50, offset: PageOffset = 0,
    account: dict = Depends(require_candidate), db: Connection = Depends(get_db),
) -> dict:
    return appointments.list_candidate_appointments(db, actor=account, limit=limit, offset=offset)
