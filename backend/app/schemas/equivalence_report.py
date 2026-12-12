"""Transport models for owned reports and administrator review."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.schemas.equivalence import EquivalenceInput, EquivalenceResult
from app.schemas.equivalence_dossier import DocumentKind, DossierBody

FinalOutcome = Literal["approved", "rejected"]
ReviewStatus = Literal["pending_review", "approved", "rejected"]
StaleReason = Literal["dossier_changed", "curriculum_changed", "comparison_changed", "newer_report"]


class ReportDecisionCreate(DossierBody):
    outcome: FinalOutcome
    justification: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]

    @field_validator("justification")
    @classmethod
    def valid_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("La justification contient un caractère invalide.")
        return value


class ReportDecision(BaseModel):
    outcome: FinalOutcome
    justification: str
    decided_at: datetime


class AdminReportDecision(ReportDecision):
    reviewer_id: int


class ReportSummary(BaseModel):
    id: int
    request_id: int
    request_version: int
    target_program_code: str
    target_year: int
    target_track: str | None
    created_at: datetime
    review_status: ReviewStatus
    stale_reason: StaleReason | None
    comparison_status: Literal["computed", "insufficient_evidence"]


class DocumentReference(BaseModel):
    document_id: int
    document_type: DocumentKind
    sha256: str


class ReportDetail(ReportSummary):
    input: EquivalenceInput
    comparison: EquivalenceResult
    document_references: list[DocumentReference]
    decision: ReportDecision | None


class AdminReportSummary(ReportSummary):
    candidate_id: int
    candidate_name: str


class AdminReportDetail(ReportDetail, AdminReportSummary):
    decision: AdminReportDecision | None


class ReportList(BaseModel):
    items: list[ReportSummary]
    total: int


class AdminReportList(BaseModel):
    items: list[AdminReportSummary]
    total: int


class TargetYearOptions(BaseModel):
    target_year: int
    tracks: list[str]


class TargetOptions(BaseModel):
    program_code: str
    has_verified_plan: bool
    years: list[TargetYearOptions] = Field(default_factory=list)
