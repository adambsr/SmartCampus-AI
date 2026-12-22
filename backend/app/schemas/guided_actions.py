"""Strict candidate inputs and minimal agent-visible business projections."""

from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.account import ApplicationStatus
from app.schemas.pre_registration import ApplicationProfileUpdate


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class PageArgs(_Strict):
    limit: int = Field(default=10, ge=1, le=20)
    offset: int = Field(default=0, ge=0, le=1000)


class ProgramArgs(_Strict):
    program_code: str = Field(min_length=2, max_length=100, pattern=r"^[A-Za-z0-9-]+$")


class ApplicationArgs(_Strict):
    application_id: int = Field(gt=0)


class ApplicationPageArgs(PageArgs):
    application_id: int = Field(gt=0)


class CreateDraftArgs(ProgramArgs):
    campaign_academic_year: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{4}$")


class UpdateDraftArgs(ApplicationArgs):
    program_code: str | None = Field(default=None, min_length=2, max_length=100, pattern=r"^[A-Za-z0-9-]+$")
    campaign_academic_year: str | None = Field(default=None, pattern=r"^[0-9]{4}-[0-9]{4}$")
    profile: ApplicationProfileUpdate | None = None

    @model_validator(mode="after")
    def has_changes(self):
        if not (self.model_fields_set - {"application_id"}):
            raise ValueError("At least one draft field is required")
        if self.profile is not None and not self.profile.model_fields_set and self.model_fields_set == {"application_id", "profile"}:
            raise ValueError("At least one draft field is required")
        return self


class SubmitArgs(ApplicationArgs):
    consent: Literal[True]


class BookArgs(ApplicationArgs):
    slot_id: int = Field(gt=0)


class ApplicationItem(_Strict):
    id: int
    program_code: str
    program_name: str
    institution_code: str
    status: ApplicationStatus
    campaign_academic_year: str | None


class ApplicationList(_Strict):
    items: list[ApplicationItem]


class ProgramOptions(_Strict):
    program_code: str
    program_name: str
    institution_code: str
    open_campaign_years: list[str]
    campaign_required: bool
    required_fields: list[str]


class ApplicationRead(_Strict):
    id: int
    program_code: str
    program_name: str
    institution_code: str
    status: ApplicationStatus
    campaign_academic_year: str | None
    missing_fields: list[str]
    bookable: bool


class SlotItem(_Strict):
    id: int
    institution_code: str
    starts_at: str
    ends_at: str


class SlotList(_Strict):
    items: list[SlotItem]


class AppointmentItem(_Strict):
    id: int
    application_id: int
    institution_code: str
    starts_at: str
    ends_at: str


class AppointmentList(_Strict):
    items: list[AppointmentItem]


class GuidedStep(_Strict):
    kind: Literal["create_draft", "update_draft", "submit_application", "reserve_appointment"]
    program_code: str | None = None
    application_id: int | None = None


@dataclass(frozen=True)
class GuidedAnswer:
    text: str
    step: GuidedStep | None = None


class _Proposal(_Strict):
    model_config = ConfigDict(extra="forbid", strict=False, str_strip_whitespace=True)
    expected_latest_message_id: UUID | None


class CreateDraftProposal(_Proposal):
    tool_name: Literal["create_or_resume_draft"]
    arguments: CreateDraftArgs


class UpdateDraftProposal(_Proposal):
    tool_name: Literal["update_application_draft"]
    arguments: UpdateDraftArgs


class SubmitProposal(_Proposal):
    tool_name: Literal["submit_application"]
    arguments: SubmitArgs


class BookProposal(_Proposal):
    tool_name: Literal["reserve_appointment"]
    arguments: BookArgs


ActionProposal = Annotated[
    CreateDraftProposal | UpdateDraftProposal | SubmitProposal | BookProposal,
    Field(discriminator="tool_name"),
]
