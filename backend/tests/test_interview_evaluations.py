"""SA-80 evaluation contracts and deterministic scoring."""

from datetime import datetime, timezone
from uuid import uuid4
import json

import pytest
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import create_app
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.interview_evaluation import CandidateInterviewEvaluation, CandidateQuestionResult
from app.schemas.interview import InterviewAnswer
from app.schemas.interview_question import QuestionVersion
from app.services.interview_evaluator import _free_text, _single_choice


def test_interview_evaluation_routes_are_authenticated_and_exposed():
    with TestClient(create_app()) as client:
        paths = client.get("/openapi.json").json()["paths"]
    expected = {
        "/api/v1/candidates/me/applications/{application_id}/interview-evaluation": {"get"},
        "/api/v1/interviewers/me/applications/{application_id}/interview-evaluations": {"get", "post"},
        "/api/v1/admin/interview-evaluations": {"get"},
    }
    for path, methods in expected.items():
        for method in methods:
            assert paths[path][method]["security"] == [{"accountBearer": []}]


def test_candidate_report_contract_rejects_internal_rubric_fields():
    result = CandidateQuestionResult(sequence=1, earned_points=1, max_points=1,
                                     status="assessed", feedback="Réponse exacte.")
    report = CandidateInterviewEvaluation(
        evaluation_id=uuid4(), attempt_id=uuid4(), application_id=7, generation=1,
        completed_at=datetime.now(timezone.utc), question_results=[result], level_summary="Synthèse.",
        strengths=[], difficulties=[], motivation_observations=[], support_suggestions=[],
    )
    serialized = report.model_dump_json()
    for private_field in ("reference_answer", "correct_option_id", "criteria", "evidence", "candidate_answer"):
        assert private_field not in serialized
    with pytest.raises(ValidationError):
        CandidateQuestionResult(sequence=1, earned_points=1, max_points=1, status="assessed",
                                feedback="Feedback.", correct_option_id="secret")


def test_single_choice_evaluation_uses_pinned_question_version_and_bank_key():
    question_id = uuid4()
    question = QuestionVersion.model_validate({
        "question_id": question_id, "program_code": "IIT", "version": 4,
        "created_at": datetime.now(timezone.utc), "prompt": "Select the stack structure.",
        "difficulty": "beginner", "answer": {"type": "single_choice", "options": [
            {"id": "stack", "text": "Stack"}, {"id": "queue", "text": "Queue"}], "correct_option_id": "stack"},
        "criteria": [{"code": "lifo", "competency_code": "data_structures", "description": "Recognizes LIFO.", "max_points": 2}],
    })
    turn = {"id": uuid4(), "sequence_number": 1, "question_id": question_id, "question_version": 4}
    answer = TypeAdapter(InterviewAnswer).validate_python({"type": "single_choice", "option_id": "stack"})
    result = _single_choice(turn, question, answer)
    assert (result.question_id, result.question_version) == (question_id, 4)
    assert result.earned_points == 2 and result.status == "assessed"
    assert result.correct_option_id == "stack"


def test_free_text_evaluation_checks_exact_rubric_score_and_answer_evidence():
    question_id, turn_id = uuid4(), uuid4()
    question = QuestionVersion.model_validate({
        "question_id": question_id, "program_code": "IIT", "version": 2,
        "created_at": datetime.now(timezone.utc), "prompt": "Explain a queue.", "difficulty": "intermediate",
        "answer": {"type": "free_text", "reference_answer": "FIFO data structure."},
        "criteria": [{"code": "fifo", "competency_code": "data_structures", "description": "Defines FIFO.", "max_points": 3}],
    })
    result_payload = {"answer_assessment": "correct", "feedback": "Bonne explication.", "criteria": [{
        "code": "fifo", "score": 3, "assessment": "met", "explanation": "The answer states FIFO.",
        "evidence": ["items leave in first-in order"],
    }]}

    class Model:
        def generate_private_json(self, messages, schema, timeout, *, endpoint=None):
            assert endpoint is not None and "FIFO" in messages[1]["content"]
            return json.dumps(result_payload)

    settings = Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434")
    turn = {"id": turn_id, "sequence_number": 1, "question_id": question_id, "question_version": 2}
    answer = TypeAdapter(InterviewAnswer).validate_python({"type": "free_text", "text": "Items leave in first-in order."})
    result = _free_text(turn, question, answer, model=Model(), settings=settings)
    assert result.earned_points == 3 and result.criteria[0].evidence[0].turn_id == turn_id

    result_payload["criteria"][0]["evidence"] = ["unsupported quote"]
    with pytest.raises(AppError, match="unsupported evidence"):
        _free_text(turn, question, answer, model=Model(), settings=settings)
