"""Candidate transport models. The SA-71 input stays in equivalence.py."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, create_model, field_validator

from app.schemas.equivalence import CandidateBackground, CandidateSubject, SubjectSource

DocumentKind = Literal["transcript", "syllabus"]
ParseStatus = Literal["complete", "partial", "needs_ocr", "unreadable"]
AcademicStatus = Literal["pending", "extracted", "partial", "no_data", "failed", "skipped"]
ProgramCode = Annotated[str, StringConstraints(min_length=2, max_length=40, strip_whitespace=True)]
TargetYear = Annotated[int, Field(strict=True, ge=1, le=6)]
TargetTrack = Annotated[str, StringConstraints(min_length=1, max_length=80, strip_whitespace=True, pattern=r"^[^\x00]+$")]


class DossierBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


class DossierCreate(DossierBody):
    target_program_code: ProgramCode
    candidate_background: CandidateBackground = Field(default_factory=CandidateBackground)
    target_year: TargetYear = 1
    target_track: TargetTrack | None = None


class DossierUpdate(DossierBody):
    target_program_code: ProgramCode = Field(default_factory=lambda: None)
    candidate_background: CandidateBackground = Field(default_factory=lambda: None)
    target_year: TargetYear = Field(default_factory=lambda: None)
    target_track: TargetTrack | None = None


class ConfirmReview(DossierBody):
    confirmed: StrictBool = Field(json_schema_extra={"const": True})

    @field_validator("confirmed")
    @classmethod
    def require_confirmation(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Explicit confirmation is required")
        return value


def _subject_fields(*, partial: bool) -> dict:
    fields = {}
    for name, field in CandidateSubject.model_fields.items():
        if name in {"subject_id", "origin", "extraction_confidence"}:
            continue
        annotation = field.rebuild_annotation()
        if partial and name == "name":
            fields[name] = (annotation, Field(default_factory=lambda: None))
        elif partial and name in {"keywords", "sources"}:
            fields[name] = (annotation, Field(default_factory=list))
        else:
            fields[name] = (annotation, field)
    return fields


SubjectCreate = create_model("EquivalenceSubjectCreate", __base__=DossierBody, **_subject_fields(partial=False))
SubjectUpdate = create_model("EquivalenceSubjectUpdate", __base__=DossierBody, **_subject_fields(partial=True))


class Diagnostic(BaseModel):
    code: str
    page_number: int | None = None


class DocumentDetail(BaseModel):
    id: int
    document_type: DocumentKind
    original_name: str
    format: Literal["pdf", "docx"]
    mime_type: str
    size_bytes: int
    page_count: int | None
    parse_status: ParseStatus | None
    academic_status: AcademicStatus
    diagnostics: list[Diagnostic]
    created_at: datetime
    superseded_at: datetime | None


class SourceEvidence(SubjectSource):
    snippets: dict[str, str]


class SubjectDetail(CandidateSubject):
    evidence: list[SourceEvidence] = Field(default_factory=list)


class DossierSummary(BaseModel):
    id: int
    target_program_code: str
    target_program_name: str
    target_institution: str
    target_year: int
    target_track: str | None
    request_version: int
    confirmed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class DossierDetail(DossierSummary):
    candidate_background: CandidateBackground
    documents: list[DocumentDetail]
    subjects: list[SubjectDetail]
    has_reports: bool


class DossierList(BaseModel):
    items: list[DossierSummary]
    total: int
