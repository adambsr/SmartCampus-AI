"""Shared SA-70/SA-71/SA-72 contract: the models accept the documented examples and reject bad data."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from app.schemas.equivalence import (
    CandidateSubject, EquivalenceInput, EquivalenceResult, MatchingThresholds, SubjectHours, SubjectMatch,
)

SUBJECT = {
    "subject_id": 501, "name": "Bases de données relationnelles", "language": "fr", "level": "L2",
    "semester": 1, "academic_year": "2024-2025",
    "hours": {"total": 42, "lecture": 21, "tutorial": 10.5, "practical": 10.5},
    "credits": 4, "credit_system": "ects", "coefficient": 2, "grade": 13.5, "grade_scale": 20,
    "passed": True, "description": "Modèle relationnel, SQL", "keywords": ["SQL"],
    "origin": "corrected", "extraction_confidence": None,
    "sources": [{"document_id": 17, "document_type": "transcript", "page_number": 2},
                {"document_id": 18, "document_type": "syllabus", "page_number": None}],
}
INPUT = {"request_id": 42, "request_version": 3, "target_program_code": "IIT-ING-GI",
         "candidate_background": {"diploma": "licence", "country": "TN", "graduation_year": 2026},
         "subjects": [SUBJECT]}
TARGET = {"code": "GI1-S1-BD", "name": "Bases de données", "semester": 1, "hours": 42,
          "credits": 4, "credit_system": "ects"}


def test_documented_input_example_is_valid() -> None:
    data = EquivalenceInput.model_validate(INPUT)
    subject = data.subjects[0]
    assert subject.passed is True and subject.extraction_confidence is None
    assert [s.document_type for s in subject.sources] == ["transcript", "syllabus"]
    assert SubjectHours(lecture=20, practical=10).effective_total() == 30
    assert SubjectHours().effective_total() is None


@pytest.mark.parametrize("change", [
    {"credits": 4, "credit_system": None},
    {"grade": 13, "grade_scale": None},
    {"grade": 25, "grade_scale": 20},
    {"hours": {"total": 30, "lecture": 30, "practical": 10}},
    {"extraction_confidence": 1.5},
    {"sources": [{"document_id": 1, "document_type": "photo"}]},
    {"unknown_field": 1},
])
def test_subject_rejects_inconsistent_values(change) -> None:
    with pytest.raises(ValidationError):
        CandidateSubject.model_validate({**SUBJECT, **change})


def test_unknown_values_stay_null() -> None:
    subject = CandidateSubject(subject_id=1, name="Algèbre")
    assert (subject.passed, subject.credits, subject.hours, subject.extraction_confidence) == (None, None, None, None)


def test_input_rejects_duplicate_subjects_and_missing_version() -> None:
    with pytest.raises(ValidationError):
        EquivalenceInput.model_validate({**INPUT, "subjects": [SUBJECT, SUBJECT]})
    with pytest.raises(ValidationError):
        EquivalenceInput.model_validate({k: v for k, v in INPUT.items() if k != "request_version"})


def test_thresholds_are_configurable_and_ordered() -> None:
    assert MatchingThresholds().model_dump() == {"equivalent": 0.75, "partial": 0.5}
    assert MatchingThresholds(equivalent=0.8, partial=0.6).partial == 0.6
    with pytest.raises(ValidationError):
        MatchingThresholds(equivalent=0.5, partial=0.7)


def test_result_example_and_insufficient_evidence_rules() -> None:
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    result = EquivalenceResult.model_validate({
        "request_id": 42, "request_version": 3, "target_program_code": "IIT-ING-GI", "method": "sa71-v1",
        "computed_at": now, "status": "computed", "overall_rate": 63.5, "confidence": "medium",
        "coverage": {"matched_hours": 42, "required_hours": 600},
        "matches": [{"target_subject": TARGET, "candidate_subject_ids": [501], "status": "equivalent",
                     "score": 0.91, "evidence": {"content_similarity": 0.88, "hours_ratio": 1.0}}],
        "missing_subjects": [{**TARGET, "code": "GI1-S2-RES", "name": "Réseaux"}],
    })
    assert result.thresholds.equivalent == 0.75
    empty = EquivalenceResult(request_id=42, request_version=3, target_program_code="IIT-ING-GI",
                              method="sa71-v1", computed_at=now, status="insufficient_evidence",
                              warnings=["Aucune matière exploitable"])
    assert empty.overall_rate is None
    with pytest.raises(ValidationError):
        EquivalenceResult(request_id=1, request_version=1, target_program_code="X1", method="m",
                          computed_at=now, status="insufficient_evidence", overall_rate=10)
    with pytest.raises(ValidationError):
        SubjectMatch(target_subject=TARGET, candidate_subject_ids=[1], status="insufficient_evidence", score=0.4)
    with pytest.raises(ValidationError):
        SubjectMatch(target_subject=TARGET, candidate_subject_ids=[1], status="partial")
