import re
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, NaiveDatetime, StrictBool, WithJsonSchema, field_validator

ResourceId = Annotated[int, Field(ge=1, le=2**63 - 1)]
LOCAL_TIME = r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}(:[0-9]{2}(\.[0-9]{1,6})?)?$"
TunisLocalTime = Annotated[
    NaiveDatetime, WithJsonSchema({"type": "string", "pattern": LOCAL_TIME, "description": "Africa/Tunis local time"})
]


class SlotCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    institution_code: str = Field(min_length=1, max_length=20)
    starts_at_local: TunisLocalTime
    ends_at_local: TunisLocalTime

    @field_validator("starts_at_local", "ends_at_local", mode="before")
    @classmethod
    def require_local_time(cls, value: object) -> object:
        if not isinstance(value, str) or not re.fullmatch(LOCAL_TIME, value):
            raise ValueError("Use an ISO local date and time in Africa/Tunis without an offset.")
        return value


class AppointmentConfirm(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_id: Annotated[ResourceId, Field(strict=True)]
    confirm: StrictBool


class AvailableSlot(BaseModel):
    id: int
    institution_code: str
    starts_at: AwareDatetime
    ends_at: AwareDatetime


class StaffBooking(BaseModel):
    id: int
    candidate_id: int
    application_id: int
    confirmed_at: AwareDatetime


class InterviewerSlot(AvailableSlot):
    appointment: StaffBooking | None


class Appointment(AvailableSlot):
    application_id: int
    slot_id: int
    confirmed_at: AwareDatetime


class AvailableSlots(BaseModel):
    items: list[AvailableSlot]


class InterviewerSlots(BaseModel):
    items: list[InterviewerSlot]


class Appointments(BaseModel):
    items: list[Appointment]
