"""SA-80 evaluation contracts and deterministic scoring."""

from datetime import datetime, timezone
import json
from pathlib import Path
from uuid import uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import TypeAdapter, ValidationError

from app.main import create_app
from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.interview_evaluation import CandidateInterviewEvaluation, CandidateQuestionResult
from app.schemas.interview import InterviewAnswer
from app.schemas.interview_question import QuestionRevision, QuestionVersion
from app.services.interview_evaluator import _free_text, _single_choice, evaluate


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


def test_documented_interview_evaluation_contract_matches_runtime():
    root = Path(__file__).resolve().parents[2]
    documented = yaml.safe_load((root / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    runtime = create_app().openapi()
    for path, methods in runtime["paths"].items():
        if "interview-evaluation" not in path:
            continue
        for method, operation in methods.items():
            contract = documented["paths"][path.removeprefix("/api/v1")][method]
            assert contract["security"] == operation["security"] == [{"accountBearer": []}]
            assert contract.get("parameters", []) == operation.get("parameters", [])
            assert contract.get("requestBody") == operation.get("requestBody")
            for code, response in contract["responses"].items():
                if code.startswith("2"):
                    assert response == operation["responses"][code]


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


def free_text_fixture():
    question_id, turn_id = uuid4(), uuid4()
    question = QuestionVersion.model_validate({
        "question_id": question_id, "program_code": "IIT", "version": 2,
        "created_at": datetime.now(timezone.utc), "prompt": "Explain a queue.", "difficulty": "intermediate",
        "answer": {"type": "free_text", "reference_answer": "FIFO data structure."},
        "criteria": [{"code": "fifo", "competency_code": "data_structures", "description": "Defines FIFO.", "max_points": 3}],
    })
    turn = {"id": turn_id, "sequence_number": 1, "question_id": question_id, "question_version": 2}
    answer = TypeAdapter(InterviewAnswer).validate_python({"type": "free_text", "text": "Items leave in first-in order."})
    return turn, question, answer


class StructuredResponseModel:
    def __init__(self, response):
        self.response = response
        self.calls = 0

    def generate_private_json(self, _messages, _schema, _timeout, *, endpoint=None):
        assert endpoint is not None
        self.calls += 1
        if isinstance(self.response, Exception):
            raise self.response
        return self.response


@pytest.mark.parametrize("payload", [
    {"answer_assessment": "correct", "feedback": "Valid.", "criteria": [{
        "code": "fifo", "score": 4, "assessment": "met", "explanation": "Valid.", "evidence": ["first-in order"],
    }]},
    {"answer_assessment": "correct", "feedback": "Valid.", "criteria": []},
    {"answer_assessment": "unknown", "feedback": "Valid.", "criteria": []},
])
def test_free_text_evaluator_rejects_scores_above_exact_max_and_missing_or_invalid_criteria(payload):
    turn, question, answer = free_text_fixture()
    model = StructuredResponseModel(json.dumps(payload))
    settings = Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434")
    with pytest.raises(AppError) as error:
        _free_text(turn, question, answer, model=model, settings=settings)
    assert error.value.code == "LLM_INVALID_RESPONSE"
    assert model.calls == 1


@pytest.mark.parametrize("response", ["not-json", '{"answer_assessment":"correct"}',
                                       '{"answer_assessment":"correct","feedback":"ok","criteria":[{"code":"fifo","score":101,"assessment":"met","explanation":"x","evidence":["first-in order"]}]}'])
def test_free_text_evaluator_rejects_malformed_or_schema_invalid_json(response):
    turn, question, answer = free_text_fixture()
    settings = Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434")
    with pytest.raises(AppError) as error:
        _free_text(turn, question, answer, model=StructuredResponseModel(response), settings=settings)
    assert error.value.code == "LLM_INVALID_RESPONSE"


def test_unassessable_free_text_has_no_score_and_needs_no_evidence():
    turn, question, answer = free_text_fixture()
    response = json.dumps({"answer_assessment": "unassessable", "feedback": "Insufficient detail.", "criteria": [{
        "code": "fifo", "score": 0, "assessment": "unassessable", "explanation": "Insufficient answer.", "evidence": [],
    }]})
    result = _free_text(turn, question, answer, model=StructuredResponseModel(response),
                        settings=Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434"))
    assert result.status == result.criteria[0].assessment == "unassessable"
    assert result.earned_points is None and result.criteria[0].score is None


def test_free_text_evaluator_failure_is_preserved_without_live_llm():
    turn, question, answer = free_text_fixture()
    failure = AppError("LLM_TIMEOUT", "Synthetic evaluator timeout.", 504)
    with pytest.raises(AppError) as error:
        _free_text(turn, question, answer, model=StructuredResponseModel(failure),
                   settings=Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434"))
    assert error.value.code == "LLM_TIMEOUT"


def test_single_choice_is_deterministic_and_uses_every_pinned_criterion_field():
    question_id = uuid4()
    question = QuestionVersion.model_validate({
        "question_id": question_id, "program_code": "IIT", "version": 9,
        "created_at": datetime.now(timezone.utc), "prompt": "Select the stack structure.",
        "difficulty": "advanced", "answer": {"type": "single_choice", "options": [
            {"id": "stack", "text": "Stack"}, {"id": "queue", "text": "Queue"}], "correct_option_id": "stack"},
        "criteria": [{"code": "lifo", "competency_code": "data_structures", "description": "Pinned criterion.", "max_points": 7}],
    })
    turn = {"id": uuid4(), "sequence_number": 1, "question_id": question_id, "question_version": 9}
    correct = TypeAdapter(InterviewAnswer).validate_python({"type": "single_choice", "option_id": "stack"})
    incorrect = TypeAdapter(InterviewAnswer).validate_python({"type": "single_choice", "option_id": "queue"})
    first = _single_choice(turn, question, correct)
    second = _single_choice(turn, question, correct)
    wrong = _single_choice(turn, question, incorrect)
    assert first == second
    assert first.question_version == 9 and first.criteria[0].description == "Pinned criterion."
    assert first.criteria[0].max_points == 7 and first.earned_points == 7
    assert wrong.earned_points == 0 and wrong.criteria[0].max_points == 7


def test_report_provenance_uses_the_exact_passed_question_version():
    turn, pinned_question, answer = free_text_fixture()
    # A hypothetical newer bank version must not replace the version already stored on this turn.
    revised = QuestionRevision.model_validate({
        "base_version": pinned_question.version, "prompt": "A newer queue prompt.", "difficulty": "advanced",
        "answer": pinned_question.answer.model_dump(mode="json"),
        "criteria": [item.model_dump(mode="json") for item in pinned_question.criteria],
    })
    assert revised.prompt != pinned_question.prompt
    free_text_response = json.dumps({"answer_assessment": "correct", "feedback": "Valid.", "criteria": [{
        "code": "fifo", "score": 3, "assessment": "met", "explanation": "Valid.", "evidence": ["first-in order"],
    }]})
    summary_response = json.dumps({"level_summary": "Synthèse.", "strengths": [], "difficulties": [],
                                   "motivation_observations": [], "support_suggestions": []})

    class SequenceModel:
        def __init__(self): self.responses = iter([free_text_response, summary_response])
        def generate_private_json(self, _messages, _schema, _timeout, *, endpoint=None): return next(self.responses)

    settings = Settings(_env_file=None, interview_evaluation_ollama_url="http://127.0.0.1:11434")
    report = evaluate(attempt_id=uuid4(), application_id=7, generation=3,
                      turns=[({**turn, "answer": answer.model_dump(mode="json")}, pinned_question)],
                      model=SequenceModel(), settings=settings)
    result = report.question_results[0]
    assert report.generation == 3 and result.question_version == pinned_question.version
    assert result.prompt == pinned_question.prompt and result.max_points == pinned_question.max_points
