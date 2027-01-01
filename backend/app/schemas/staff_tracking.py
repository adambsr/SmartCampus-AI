from datetime import datetime
from uuid import UUID
from pydantic import BaseModel


class TrackingCandidate(BaseModel):
    id: int
    full_name: str
    email: str
    current_level: str | None
    application_count: int
    latest_application_id: int | None
    latest_application_status: str | None
    next_appointment: datetime | None


class TrackingList(BaseModel):
    total: int
    items: list[TrackingCandidate]


class TrackingAppointment(BaseModel):
    id: int
    starts_at: datetime
    ends_at: datetime
    confirmed_at: datetime


class TrackingApplication(BaseModel):
    id: int
    program_code: str
    program_name: str
    institution: str
    status: str
    submitted_at: datetime | None
    appointment: TrackingAppointment | None
    interview_status: str | None
    evaluation_id: UUID | None
    evaluation_status: str | None
    report_url: str | None


class TrackingActivity(BaseModel):
    candidate_id: int
    applications: list[TrackingApplication]
