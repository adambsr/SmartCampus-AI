"""Opt-in SA-80 queue, provenance, authorization, and append-only tests on disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import UUID

import psycopg
import pytest

from app.core.errors import AppError
from app.schemas.interview_evaluation import (
    CriterionResult, EvaluationSummary, Evidence, InterviewEvaluationReport, QuestionResult, SummaryFinding,
)
from app.schemas.interview_question import QuestionRevision
from app.services import interview_evaluations, interview_questions
from tests.test_appointments import account
from tests.test_interviews import APPLICATIONS, candidate_application, seed_mix, settings
from tests.test_interviews import interview_api as delivery_api


@pytest.fixture
def evaluation_api(delivery_api):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    command.upgrade(Config(str(root / "database/alembic.ini")), "0023_interview_eval_history")
    return delivery_api


def complete_interview(api, monkeypatch):
    monkeypatch.setattr("app.services.interviews.get_settings", lambda: settings())
    seed_mix(api)
    candidate_id, candidate_headers, application_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{application_id}/interview", headers=candidate_headers).json()
    while state["current_turn_id"]:
        question = state["current_question"]
        answer = ({"type": "single_choice", "option_id": question["options"][0]["id"]}
                  if question["answer_type"] == "single_choice" else {"type": "free_text", "text": "Example answer."})
        response = api.client.post(f"{APPLICATIONS}/{application_id}/interview/answers", headers=candidate_headers,
                                   json={"turn_id": state["current_turn_id"], "answer": answer})
        assert response.status_code == 200, response.text
        state = response.json()
    assert state["status"] == "completed"
    return candidate_id, candidate_headers, application_id, state["attempt_id"]


def report_for_turn(*, turn, question, application_id, attempt_id, generation):
    answer = {"type": "single_choice", "option_id": "first"}
    criterion_data = question.criteria[0]
    score = criterion_data.max_points
    criterion = CriterionResult(
        code=criterion_data.code, competency_code=criterion_data.competency_code,
        description=criterion_data.description, score=score, max_points=criterion_data.max_points,
        assessment="met", explanation="The answer meets the criterion.",
        evidence=[Evidence(turn_id=turn["id"], quote="option_id=first")],
    )
    return InterviewEvaluationReport(
        attempt_id=attempt_id, application_id=application_id, generation=generation,
        question_results=[QuestionResult(
            turn_id=turn["id"], sequence=turn["sequence_number"], question_id=question.question_id,
            question_version=question.version, prompt=question.prompt, answer_type="single_choice",
            candidate_answer=answer, reference_answer=None, correct_option_id="first",
            answer_assessment="correct", status="assessed", earned_points=score,
            max_points=question.max_points, feedback="Correct.", criteria=[criterion],
        )],
        summary=EvaluationSummary(
            level_summary="Demonstrates a basic concept.",
            strengths=[SummaryFinding(text="Identifies the answer.", evidence=[Evidence(
                turn_id=turn["id"], quote="option_id=first")])],
            difficulties=[], motivation_observations=[], support_suggestions=[],
        ),
    )


def test_worker_claim_retry_stale_recovery_version_provenance_and_append_only_history(evaluation_api, monkeypatch):
    api = evaluation_api
    monkeypatch.setattr("app.api.v1.endpoints.interview_evaluations.get_settings", lambda: settings())
    candidate_id, candidate_headers, application_id, attempt_id = complete_interview(api, monkeypatch)
    admin_id, admin_headers = account(api, "admin")
    request_path = f"/api/v1/admin/applications/{application_id}/interview-evaluations"
    requested = api.client.post(request_path, headers=admin_headers)
    assert requested.status_code == 202, requested.text
    first_id = UUID(requested.json()["evaluation_id"])
    repeated = api.client.post(request_path, headers=admin_headers)
    assert repeated.status_code == 202 and UUID(repeated.json()["evaluation_id"]) == first_id
    assert api.client.post(request_path, headers=candidate_headers).status_code == 403
    with pytest.raises(psycopg.Error):
        api.db.execute("DELETE FROM interview_evaluation WHERE id=%s", (first_id,))

    # Create a newer bank revision after the attempt; report provenance must remain pinned.
    first_turn = api.db.execute(
        "SELECT id, sequence_number, question_id, question_version FROM interview_turn WHERE attempt_id=%s ORDER BY sequence_number LIMIT 1",
        (attempt_id,),
    ).fetchone()
    pinned = interview_questions.get_question_version(api.db, first_turn["question_id"], first_turn["question_version"])
    revision = QuestionRevision(
        base_version=pinned.version, prompt=pinned.prompt + " Revised later.", difficulty=pinned.difficulty,
        answer=pinned.answer, criteria=pinned.criteria,
    )
    latest = interview_questions.revise_question(api.db, pinned.question_id, revision)
    assert latest.version == pinned.version + 1
    app_id, turns = interview_evaluations._load_turns(api.db, UUID(attempt_id))
    exact_turn, exact_question = next(pair for pair in turns if pair[0]["id"] == first_turn["id"])
    assert exact_question.version == first_turn["question_version"]
    assert exact_question.prompt == pinned.prompt and exact_question.prompt != latest.prompt
    assert app_id == application_id

    # A failed generation is retained; retry creates a fresh immutable generation.
    def fail_evaluation(**_kwargs):
        raise AppError("LLM_TIMEOUT", "Synthetic timeout", 504)

    monkeypatch.setattr("app.services.interview_evaluations.interview_evaluator.evaluate", fail_evaluation)
    assert interview_evaluations.process_one(api.db, settings(), model=object()) == first_id
    first = api.client.get(f"/api/v1/admin/interview-evaluations/{first_id}", headers=admin_headers).json()
    assert first["status"] == "failed" and first["failure_code"] == "LLM_TIMEOUT"
    with pytest.raises(psycopg.Error):
        api.db.execute("DELETE FROM interview_evaluation WHERE id=%s", (first_id,))
    with pytest.raises(psycopg.Error):
        api.db.execute("DELETE FROM interview_attempt WHERE id=%s", (attempt_id,))
    retry = api.client.post(f"/api/v1/admin/interview-evaluations/{first_id}/retry", headers=admin_headers)
    assert retry.status_code == 202 and retry.json()["generation"] == 2
    second_id = UUID(retry.json()["evaluation_id"])
    assert second_id != first_id
    assert api.client.post(f"/api/v1/admin/interview-evaluations/{first_id}/retry", headers=admin_headers).status_code == 409
    repeated = api.client.post(request_path, headers=admin_headers)
    assert repeated.status_code == 202 and UUID(repeated.json()["evaluation_id"]) == second_id

    # Concurrent workers cannot claim the same pending evaluation.
    barrier = Barrier(2)
    def claim():
        with api.connect() as conn:
            barrier.wait(timeout=10)
            return interview_evaluations.claim_next(conn)
    with ThreadPoolExecutor(max_workers=2) as pool:
        claims = list(pool.map(lambda _index: claim(), range(2)))
    owned = [item for item in claims if item is not None]
    assert len(owned) == 1 and owned[0][0] == second_id
    with pytest.raises(psycopg.Error):
        api.db.execute("DELETE FROM interview_evaluation WHERE id=%s", (second_id,))
    api.db.execute("UPDATE interview_evaluation SET started_at=statement_timestamp() - interval '31 minutes' WHERE id=%s", (second_id,))
    assert interview_evaluations.requeue_stale(api.db, older_than_minutes=30) == [second_id]
    assert api.db.execute("SELECT status FROM interview_evaluation WHERE id=%s", (second_id,)).fetchone()["status"] == "pending"

    def success(**kwargs):
        assert kwargs["turns"][0][1].version == first_turn["question_version"]
        assert kwargs["turns"][0][1].prompt == pinned.prompt
        return report_for_turn(turn=kwargs["turns"][0][0], question=kwargs["turns"][0][1],
                               application_id=kwargs["application_id"], attempt_id=kwargs["attempt_id"],
                               generation=kwargs["generation"])
    monkeypatch.setattr("app.services.interview_evaluations.interview_evaluator.evaluate", success)
    assert interview_evaluations.process_one(api.db, settings(), model=object()) == second_id
    completed_response = api.client.get(f"/api/v1/admin/interview-evaluations/{second_id}", headers=admin_headers)
    assert completed_response.status_code == 200, completed_response.text
    completed = completed_response.json()
    assert completed["status"] == "completed"
    assert completed["report"]["question_results"][0]["question_version"] == first_turn["question_version"]
    assert completed["report"]["question_results"][0]["prompt"] == pinned.prompt

    interviewer_id, interviewer_headers = account(api, "interviewer")
    interviewer_path = f"/api/v1/interviewers/me/applications/{application_id}/interview-evaluations"
    assert api.client.get(interviewer_path, headers=interviewer_headers).status_code == 404
    assert api.client.post(interviewer_path, headers=interviewer_headers).status_code == 404
    institution_id = api.db.execute(
        "SELECT p.institution_id FROM application a JOIN program p ON p.id=a.program_id WHERE a.id=%s",
        (application_id,),
    ).fetchone()["institution_id"]
    slot_id = api.db.execute(
        """INSERT INTO appointment_slot (interviewer_id, institution_id, starts_at, ends_at)
           VALUES (%s, %s, statement_timestamp() + interval '2 days', statement_timestamp() + interval '2 days 1 hour')
           RETURNING id""",
        (interviewer_id, institution_id),
    ).fetchone()["id"]
    api.db.execute("INSERT INTO appointment (slot_id, application_id) VALUES (%s, %s)", (slot_id, application_id))
    authorized = api.client.get(interviewer_path, headers=interviewer_headers)
    assert authorized.status_code == 200 and authorized.json()["report"]["question_results"][0]["question_version"] == pinned.version

    reviewed = api.client.post(f"/api/v1/admin/interview-evaluations/{second_id}/review", headers=admin_headers)
    assert reviewed.status_code == 200 and reviewed.json()["reviewed_by"] == admin_id
    interviewer_review = api.client.post(f"{interviewer_path}/{second_id}/review", headers=interviewer_headers)
    assert interviewer_review.status_code == 200 and interviewer_review.json()["reviewed_by"] == interviewer_id
    review = api.db.execute(
        "SELECT id, reviewer_id FROM interview_evaluation_review WHERE evaluation_id=%s ORDER BY id LIMIT 1",
        (second_id,),
    ).fetchone()
    review_id = review["id"]
    original_report = api.db.execute("SELECT report FROM interview_evaluation WHERE id=%s", (second_id,)).fetchone()["report"]
    for statement, params in (
        ("UPDATE interview_evaluation SET report='{}'::jsonb WHERE id=%s", (second_id,)),
        ("DELETE FROM interview_evaluation WHERE id=%s", (second_id,)),
        ("UPDATE interview_evaluation_review SET reviewed_at=statement_timestamp() WHERE id=%s", (review_id,)),
        ("DELETE FROM interview_evaluation_review WHERE id=%s", (review_id,)),
        ("TRUNCATE interview_evaluation", ()),
        ("TRUNCATE interview_evaluation_review", ()),
        ("DELETE FROM interview_attempt WHERE id=%s", (attempt_id,)),
    ):
        with pytest.raises(psycopg.Error):
            api.db.execute(statement, params)
    assert api.db.execute("SELECT report FROM interview_evaluation WHERE id=%s", (second_id,)).fetchone()["report"] == original_report
    assert api.db.execute("SELECT id FROM interview_evaluation_review WHERE id=%s", (review_id,)).fetchone()["id"] == review_id
    assert api.db.execute("SELECT id FROM interview_attempt WHERE id=%s", (attempt_id,)).fetchone()["id"] == UUID(attempt_id)

    # Regeneration appends a generation and leaves the completed report and review untouched.
    regenerated = api.client.post(f"/api/v1/admin/interview-evaluations/{second_id}/regenerate", headers=admin_headers)
    assert regenerated.status_code == 202 and regenerated.json()["generation"] == 3
    third_id = UUID(regenerated.json()["evaluation_id"])
    assert interview_evaluations.process_one(api.db, settings(), model=object()) == third_id
    generations = api.db.execute("SELECT generation, status FROM interview_evaluation WHERE attempt_id=%s ORDER BY generation", (attempt_id,)).fetchall()
    assert [(row["generation"], row["status"]) for row in generations] == [(1, "failed"), (2, "completed"), (3, "completed")]
    after = api.db.execute("SELECT report FROM interview_evaluation WHERE id=%s", (second_id,)).fetchone()["report"]
    assert after == original_report
    assert {row["reviewer_id"] for row in api.db.execute(
        "SELECT reviewer_id FROM interview_evaluation_review WHERE evaluation_id=%s", (second_id,)
    ).fetchall()} == {admin_id, interviewer_id}

    candidate_report = api.client.get(f"{APPLICATIONS}/{application_id}/interview-evaluation", headers=candidate_headers)
    assert candidate_report.status_code == 200
    for private_key in ("reference_answer", "correct_option_id", "criteria", "evidence", "candidate_answer"):
        assert private_key not in candidate_report.text
    _other_id, other_headers, _other_application = candidate_application(api)
    assert api.client.get(f"{APPLICATIONS}/{application_id}/interview-evaluation", headers=other_headers).status_code == 404
    assert api.client.get(f"/api/v1/admin/interview-evaluations/{third_id}", headers=candidate_headers).status_code == 403
    queue = api.client.get("/api/v1/admin/interview-evaluations", headers=admin_headers)
    assert queue.status_code == 200 and queue.json()["total"] == 3
