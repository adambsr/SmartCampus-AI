"""Opt-in SA-80 queue and candidate projection tests on disposable PostgreSQL."""

from pathlib import Path
from uuid import UUID

import pytest

from app.schemas.interview_evaluation import (
    CriterionResult, EvaluationSummary, Evidence, InterviewEvaluationReport, QuestionResult, SummaryFinding,
)
from app.services import interview_evaluations
from tests.test_interviews import APPLICATIONS, candidate_application, seed_mix, settings
from tests.test_interviews import interview_api as delivery_api
from tests.test_appointments import account


@pytest.fixture
def evaluation_api(delivery_api):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    command.upgrade(Config(str(root / "database/alembic.ini")), "0022_interview_evaluation")
    return delivery_api


def test_durable_evaluation_worker_and_candidate_safe_report(evaluation_api, monkeypatch):
    api = evaluation_api
    monkeypatch.setattr("app.services.interviews.get_settings", lambda: settings())
    monkeypatch.setattr("app.services.interview_evaluations.get_settings", lambda: settings())
    seed_mix(api)
    _candidate_id, candidate_headers, application_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{application_id}/interview", headers=candidate_headers).json()
    while state["current_turn_id"]:
        question = state["current_question"]
        answer = ({"type": "single_choice", "option_id": question["options"][0]["id"]}
                  if question["answer_type"] == "single_choice" else {"type": "free_text", "text": "Example answer."})
        response = api.client.post(f"{APPLICATIONS}/{application_id}/interview/answers", headers=candidate_headers,
                                   json={"turn_id": state["current_turn_id"], "answer": answer})
        assert response.status_code == 200, response.text
        state = response.json()

    _admin_id, admin_headers = account(api, "admin")
    requested = api.client.post(f"/api/v1/admin/applications/{application_id}/interview-evaluations", headers=admin_headers)
    assert requested.status_code == 202, requested.text
    evaluation_id = requested.json()["evaluation_id"]
    repeated = api.client.post(f"/api/v1/admin/applications/{application_id}/interview-evaluations", headers=admin_headers)
    assert repeated.status_code == 202 and repeated.json()["evaluation_id"] == evaluation_id
    attempt_id = requested.json()["attempt_id"]
    turn = api.db.execute("SELECT id, question_id, question_version FROM interview_turn WHERE attempt_id=%s ORDER BY sequence_number LIMIT 1", (attempt_id,)).fetchone()
    question = api.db.execute("SELECT prompt, criteria FROM interview_question_version WHERE question_id=%s AND version=%s",
                              (turn["question_id"], turn["question_version"])).fetchone()
    criteria_data = question["criteria"][0]
    criterion = CriterionResult(code=criteria_data["code"], competency_code=criteria_data["competency_code"],
                                description=criteria_data["description"], score=1,
                                max_points=criteria_data["max_points"], assessment="met",
                                explanation="The answer meets the criterion.", evidence=[Evidence(turn_id=turn["id"], quote="option_id=first")])
    report = InterviewEvaluationReport(
        attempt_id=attempt_id, application_id=application_id, generation=1,
        question_results=[QuestionResult(turn_id=turn["id"], sequence=1, question_id=turn["question_id"],
            question_version=turn["question_version"], prompt=question["prompt"], answer_type="single_choice",
            candidate_answer={"type": "single_choice", "option_id": "first"}, reference_answer=None,
            correct_option_id="first", answer_assessment="correct", status="assessed", earned_points=1,
            max_points=criterion.max_points, feedback="Correct.", criteria=[criterion])],
        summary=EvaluationSummary(level_summary="Demonstrates a basic concept.",
            strengths=[SummaryFinding(text="Identifies the answer.", evidence=[Evidence(turn_id=turn["id"], quote="option_id=first")])],
            difficulties=[], motivation_observations=[], support_suggestions=[]),
    )
    monkeypatch.setattr("app.services.interview_evaluations.interview_evaluator.evaluate", lambda **_kwargs: report)
    assert interview_evaluations.process_one(api.db, settings(), model=object()) == UUID(evaluation_id)

    candidate_response = api.client.get(f"{APPLICATIONS}/{application_id}/interview-evaluation", headers=candidate_headers)
    assert candidate_response.status_code == 200, candidate_response.text
    candidate_json = candidate_response.json()
    assert candidate_json["question_results"][0]["earned_points"] == 1
    for private_key in ("reference_answer", "correct_option_id", "criteria", "evidence", "candidate_answer"):
        assert private_key not in candidate_response.text
    other_id, other_headers, _ = candidate_application(api)
    assert other_id != _candidate_id
    assert api.client.get(f"{APPLICATIONS}/{application_id}/interview-evaluation", headers=other_headers).status_code == 404
    staff_response = api.client.get(f"/api/v1/admin/interview-evaluations/{evaluation_id}", headers=admin_headers)
    assert staff_response.status_code == 200 and staff_response.json()["report"]["question_results"][0]["correct_option_id"] == "first"
    queue = api.client.get("/api/v1/admin/interview-evaluations", headers=admin_headers)
    assert queue.status_code == 200 and queue.json()["total"] == 1
    reviewed = api.client.post(f"/api/v1/admin/interview-evaluations/{evaluation_id}/review", headers=admin_headers)
    assert reviewed.status_code == 200 and reviewed.json()["reviewed_by"] == _admin_id
