"""Shared SA-70 → SA-71 → SA-72 equivalence contract.

SA-70 (candidate dossier) builds an ``EquivalenceInput`` from subjects the candidate
has reviewed. SA-71 (subject matching) returns an ``EquivalenceResult``. SA-72
(report and human review) stores that result and lets an administrator decide.
The result is an indicative pre-analysis, never an academic decision.

See docs/Sprint 2/sa70-sa71-sa72-equivalence-contract.md for the rules behind each field.
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

SourceDocumentType = Literal["transcript", "syllabus", "diploma", "other"]
CreditSystem = Literal["ects", "tn_lmd", "us_credit_hours", "other"]
ValueOrigin = Literal["extracted", "corrected", "manual"]
MatchStatus = Literal["equivalent", "partial", "insufficient_evidence"]
Confidence = Literal["low", "medium", "high"]
_ACADEMIC_YEAR = r"^\d{4}-\d{4}$"


class _Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# Input: SA-70 → SA-71 ------------------------------------------------------------

class SubjectSource(_Contract):
    """Where a subject's values were read. A subject may cite a transcript and a syllabus."""

    document_id: int = Field(gt=0, description="SA-70 candidate document id (never an official RAG document).")
    document_type: SourceDocumentType
    page_number: int | None = Field(default=None, ge=1)


class SubjectHours(_Contract):
    """Teaching hours. Unknown values are null, never 0."""

    total: float | None = Field(default=None, ge=0)
    lecture: float | None = Field(default=None, ge=0)
    tutorial: float | None = Field(default=None, ge=0)
    practical: float | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def parts_fit_total(self) -> "SubjectHours":
        parts = [v for v in (self.lecture, self.tutorial, self.practical) if v is not None]
        if self.total is not None and parts and sum(parts) > self.total + 0.5:
            raise ValueError("lecture + tutorial + practical hours exceed total")
        return self

    def effective_total(self) -> float | None:
        """Total hours, or the sum of the parts when only parts are known."""
        if self.total is not None:
            return self.total
        parts = [v for v in (self.lecture, self.tutorial, self.practical) if v is not None]
        return sum(parts) if parts else None


class CandidateBackground(_Contract):
    diploma: str | None = Field(default=None, max_length=120, examples=["licence"])
    specialty: str | None = Field(default=None, max_length=200)
    institution_name: str | None = Field(default=None, max_length=200)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$", description="ISO 3166-1 alpha-2")
    graduation_year: int | None = Field(default=None, ge=1950, le=2100)


class CandidateSubject(_Contract):
    subject_id: int = Field(gt=0, description="SA-70 row id, so the report can point back to it.")
    name: str = Field(min_length=1, max_length=300, description="Exactly as on the transcript.")
    language: str | None = Field(default=None, max_length=10)
    level: str | None = Field(default=None, max_length=20, examples=["L2"])
    semester: int | None = Field(default=None, ge=1, le=12)
    academic_year: str | None = Field(default=None, pattern=_ACADEMIC_YEAR)
    hours: SubjectHours | None = None
    credits: float | None = Field(default=None, ge=0)
    credit_system: CreditSystem | None = None
    coefficient: float | None = Field(default=None, ge=0)
    grade: float | None = Field(default=None, ge=0)
    grade_scale: float | None = Field(default=None, gt=0, examples=[20])
    passed: bool | None = Field(default=None, description="null when the transcript does not say.")
    description: str | None = Field(default=None, max_length=20000, description="Syllabus content.")
    keywords: list[str] = Field(default_factory=list, max_length=100)
    origin: ValueOrigin = "extracted"
    extraction_confidence: float | None = Field(
        default=None, ge=0, le=1, description="null when it cannot be measured reliably.")
    sources: list[SubjectSource] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def consistent_units(self) -> "CandidateSubject":
        if self.credits is not None and self.credit_system is None:
            raise ValueError("credit_system is required when credits are given")
        if (self.grade is None) != (self.grade_scale is None):
            raise ValueError("grade and grade_scale go together")
        if self.grade is not None and self.grade > self.grade_scale:
            raise ValueError("grade cannot exceed grade_scale")
        return self


class EquivalenceInput(_Contract):
    """Reviewed dossier data that SA-70 hands to SA-71. One target program per request."""

    request_id: int = Field(gt=0)
    request_version: int = Field(ge=1, description="Increases at each candidate correction.")
    target_program_code: str = Field(min_length=2, max_length=40, examples=["IIT-ING-GI"])
    target_year: int = Field(default=1, ge=1, le=6, description="Year of the official plan to cover (SA-71).")
    target_track: str | None = Field(
        default=None, min_length=1, max_length=80, examples=["GLID"],
        description="Track of the official plan; required when that year has tracks (SA-71).")
    candidate_background: CandidateBackground = Field(default_factory=CandidateBackground)
    subjects: list[CandidateSubject] = Field(default_factory=list, max_length=300)

    @model_validator(mode="after")
    def unique_subjects(self) -> "EquivalenceInput":
        ids = [s.subject_id for s in self.subjects]
        if len(ids) != len(set(ids)):
            raise ValueError("subject_id values must be unique")
        return self


# Output: SA-71 → SA-72 -----------------------------------------------------------

class MatchingThresholds(_Contract):
    """Configurable score limits. Stored with each result so old reports stay explainable."""

    equivalent: float = Field(default=0.75, gt=0, le=1)
    partial: float = Field(default=0.5, gt=0, le=1)

    @model_validator(mode="after")
    def ordered(self) -> "MatchingThresholds":
        if self.partial >= self.equivalent:
            raise ValueError("partial threshold must be below equivalent threshold")
        return self


class TargetSubject(_Contract):
    """One subject of the official cycle ingénieur study plan (verified data only)."""

    code: str
    name: str
    semester: int | None = Field(default=None, ge=1, le=12)
    hours: float | None = Field(default=None, ge=0)
    credits: float | None = Field(default=None, ge=0)
    credit_system: CreditSystem | None = None


class MatchEvidence(_Contract):
    content_similarity: float | None = Field(default=None, ge=0, le=1)
    hours_ratio: float | None = Field(default=None, ge=0)
    credits_ratio: float | None = Field(default=None, ge=0)
    passed: bool | None = None


class SubjectMatch(_Contract):
    target_subject: TargetSubject
    candidate_subject_ids: list[int] = Field(min_length=1)
    status: MatchStatus
    score: float | None = Field(default=None, ge=0, le=1, description="null when evidence is insufficient.")
    evidence: MatchEvidence = Field(default_factory=MatchEvidence)
    reasons: list[str] = Field(default_factory=list, description="Short French sentences for the report.")

    @model_validator(mode="after")
    def score_matches_status(self) -> "SubjectMatch":
        if (self.status == "insufficient_evidence") != (self.score is None):
            raise ValueError("score is null exactly when status is insufficient_evidence")
        return self


class Coverage(_Contract):
    """Each candidate subject's hours and credits are counted once, even if it supports several targets."""

    matched_hours: float | None = Field(default=None, ge=0)
    required_hours: float | None = Field(default=None, ge=0)
    matched_credits: float | None = Field(default=None, ge=0)
    required_credits: float | None = Field(default=None, ge=0)


class ComparisonScope(_Contract):
    """What exactly was compared, so SA-72 reports stay traceable (SA-71 extension)."""

    target_year: int = Field(ge=1, le=6)
    track: str | None = None
    study_plan_id: int | None = Field(default=None, gt=0, description="null when no verified plan exists.")
    study_plan_title: str | None = None
    source_file: str | None = None
    source_url: str | None = None
    source_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    source_verified_at: datetime | None = Field(
        default=None, description="When the plan data was checked against the original PDF.")
    source_academic_year: str | None = Field(
        default=None, pattern=_ACADEMIC_YEAR, description="Academic year printed in the source, if any.")
    confirmed_academic_year: str | None = Field(
        default=None, pattern=_ACADEMIC_YEAR,
        description="Academic year the plan is confirmed to apply to; null when not confirmed.")
    required_subjects: int = Field(default=0, ge=0)
    excluded_optional_subjects: int = Field(default=0, ge=0)


class EquivalenceResult(_Contract):
    """Indicative pre-analysis. SA-72 always starts its report as « à examiner »."""

    request_id: int = Field(gt=0)
    request_version: int = Field(ge=1, description="Copied from the input; SA-72 flags outdated reports.")
    target_program_code: str
    method: str = Field(examples=["sa71-v1"])
    computed_at: datetime
    status: Literal["computed", "insufficient_evidence"]
    overall_rate: float | None = Field(default=None, ge=0, le=100, description="Indicative only.")
    confidence: Confidence | None = None
    thresholds: MatchingThresholds = Field(default_factory=MatchingThresholds)
    coverage: Coverage = Field(default_factory=Coverage)
    scope: ComparisonScope | None = Field(default=None, description="Filled by SA-71 (extension agreed 12 Dec 2026).")
    matches: list[SubjectMatch] = Field(default_factory=list)
    missing_subjects: list[TargetSubject] = Field(default_factory=list)
    unmatched_candidate_subject_ids: list[int] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def insufficient_has_no_rate(self) -> "EquivalenceResult":
        if self.status == "insufficient_evidence" and self.overall_rate is not None:
            raise ValueError("overall_rate must be null when evidence is insufficient")
        if self.status == "computed" and self.overall_rate is None:
            raise ValueError("a computed result needs an overall_rate")
        return self
