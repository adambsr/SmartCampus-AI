from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints, StrictBool

from app.schemas.account import CandidateApplication

ProgramCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
AcademicYear = Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{4}$")]
ProfileText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_code: ProgramCode
    campaign_academic_year: AcademicYear | None = None


class ApplicationProfileUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: ProfileText | None = None
    current_level: ProfileText | None = None
    bac_section: ProfileText | None = None
    last_diploma: ProfileText | None = None
    last_diploma_specialty: ProfileText | None = None


class ApplicationDraftUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    program_code: ProgramCode | None = None
    campaign_academic_year: AcademicYear | None = None
    profile: ApplicationProfileUpdate | None = None


class ApplicationSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consent: StrictBool


class ApplicationProfile(ApplicationProfileUpdate):
    full_name: str
    current_level: str | None
    bac_section: str | None
    last_diploma: str | None
    last_diploma_specialty: str | None
    email: str


class SubmissionIssue(BaseModel):
    field: str
    reason: str


class EligibilityComparison(BaseModel):
    field: str
    result: Literal["listed", "not_listed"]


class EligibilityGuidance(BaseModel):
    source_url: str
    entry_level: str
    comparisons: list[EligibilityComparison]


class ApplicationDetail(CandidateApplication):
    program_code: str
    campaign_academic_year: str | None
    profile: ApplicationProfile
    submission_issues: list[SubmissionIssue]
    eligibility_guidance: EligibilityGuidance | None
