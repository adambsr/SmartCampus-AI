"""Durable SA-80 evaluation queue, report access, and staff review acknowledgments."""

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.interview_evaluation import (
    CandidateInterviewEvaluation, CandidateQuestionResult, EvaluationList, InterviewEvaluationReport,
    StaffEvaluation, StaffEvaluationListItem,
)
from app.services import interview_evaluator, interview_questions
from app.services.ollama import OllamaChatModel

_STAFF_REPORT = """
    SELECT e.id AS evaluation_id, e.attempt_id, a.id AS application_id, a.user_id AS candidate_id,
           u.full_name AS candidate_name, i.code AS institution_code, e.generation, e.status,
           e.requested_at, e.started_at, e.completed_at, e.requested_by, e.evaluator, e.model,
           e.evaluator_version, e.failure_code, e.report,
           r.reviewer_id AS reviewed_by, r.reviewed_at
    FROM interview_evaluation e
    JOIN interview_attempt ia ON ia.id = e.attempt_id
    JOIN application a ON a.id = ia.application_id
    JOIN app_user u ON u.id = a.user_id
    JOIN program p ON p.id = a.program_id
    JOIN institution i ON i.id = p.institution_id
    LEFT JOIN LATERAL (
        SELECT reviewer_id, reviewed_at FROM interview_evaluation_review
        WHERE evaluation_id = e.id ORDER BY reviewed_at DESC, id DESC LIMIT 1
    ) r ON true
"""


def _candidate_id(actor: dict) -> int:
    if actor.get("role") != "candidate":
        raise AppError("FORBIDDEN", "Candidate access is required.", 403)
    return actor["id"]


def _staff_role(actor: dict) -> str:
    role = actor.get("role")
    if role not in {"admin", "interviewer"}:
        raise AppError("FORBIDDEN", "Staff access is required.", 403)
    return role


def _application_attempt(conn: Connection, application_id: int) -> dict:
    row = conn.execute(
        """SELECT a.id AS application_id, a.user_id AS candidate_id,
                  a.status::text AS application_status, p.institution_id, i.code AS institution_code,
                  ia.id AS attempt_id, ia.status AS attempt_status
           FROM application a JOIN program p ON p.id = a.program_id
           JOIN institution i ON i.id = p.institution_id
           LEFT JOIN interview_attempt ia ON ia.application_id = a.id
           WHERE a.id = %s""",
        (application_id,),
    ).fetchone()
    if row is None:
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    return row


def _authorize_application(conn: Connection, actor: dict, application_id: int) -> dict:
    role = _staff_role(actor)
    row = _application_attempt(conn, application_id)
    if role == "interviewer":
        assigned = conn.execute(
            """SELECT 1 FROM appointment ap
               JOIN appointment_slot s ON s.id = ap.slot_id
               WHERE ap.application_id = %s AND s.interviewer_id = %s
                 AND s.institution_id = %s""",
            (application_id, actor["id"], row["institution_id"]),
        ).fetchone()
        if assigned is None:
            raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    if row["attempt_id"] is None:
        raise AppError("INTERVIEW_NOT_FOUND", "The interview has not been started.", 404)
    return row


def _get_record(conn: Connection, evaluation_id: UUID, *, lock: bool = False) -> dict:
    suffix = " FOR UPDATE OF e" if lock else ""
    row = conn.execute(_STAFF_REPORT + " WHERE e.id = %s" + suffix, (evaluation_id,)).fetchone()
    if row is None:
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The interview evaluation was not found.", 404)
    return row


def _staff_model(row: dict) -> StaffEvaluation:
    report = _validated_report(row["report"])
    return StaffEvaluation(
        evaluation_id=row["evaluation_id"], attempt_id=row["attempt_id"], application_id=row["application_id"],
        candidate_id=row["candidate_id"], candidate_name=row["candidate_name"],
        institution_code=row["institution_code"], generation=row["generation"], status=row["status"],
        requested_at=row["requested_at"], started_at=row["started_at"], completed_at=row["completed_at"],
        requested_by=row["requested_by"], evaluator=row["evaluator"], model=row["model"],
        evaluator_version=row["evaluator_version"], failure_code=row["failure_code"],
        reviewed_by=row["reviewed_by"], reviewed_at=row["reviewed_at"], report=report,
    )


def _validated_report(raw: object) -> InterviewEvaluationReport | None:
    if raw is None:
        return None
    payload = raw if isinstance(raw, (str, bytes, bytearray)) else json.dumps(raw, ensure_ascii=False)
    return InterviewEvaluationReport.model_validate_json(payload)


def _latest(conn: Connection, attempt_id: UUID) -> dict | None:
    return conn.execute(
        _STAFF_REPORT + " WHERE e.attempt_id = %s ORDER BY e.generation DESC LIMIT 1",
        (attempt_id,),
    ).fetchone()


def _create_generation(conn: Connection, attempt_id: UUID, actor_id: int, generation: int, model: str) -> dict:
    evaluation_id = uuid4()
    conn.execute(
        """INSERT INTO interview_evaluation
           (id, attempt_id, generation, requested_by, model, evaluator_version)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (evaluation_id, attempt_id, generation, actor_id, model, interview_evaluator.EVALUATOR_VERSION),
    )
    return _get_record(conn, evaluation_id)


def request_evaluation(
    conn: Connection, *, actor: dict, application_id: int, settings: Settings,
) -> tuple[StaffEvaluation, bool]:
    _staff_role(actor)
    with conn.transaction():
        row = _authorize_application(conn, actor, application_id)
        attempt = conn.execute(
            "SELECT id, status FROM interview_attempt WHERE id = %s FOR UPDATE", (row["attempt_id"],),
        ).fetchone()
        if attempt["status"] != "completed":
            raise AppError("INTERVIEW_NOT_COMPLETE", "Only a completed interview can be evaluated.", 409)
        latest = _latest(conn, attempt["id"])
        if latest is not None:
            return _staff_model(latest), False
        created = _create_generation(conn, attempt["id"], actor["id"], 1, settings.llm_model)
        return _staff_model(created), True


def get_latest_for_staff(conn: Connection, *, actor: dict, application_id: int) -> StaffEvaluation:
    row = _authorize_application(conn, actor, application_id)
    latest = _latest(conn, row["attempt_id"])
    if latest is None:
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "No evaluation has been requested.", 404)
    return _staff_model(latest)


def get_for_staff(conn: Connection, *, actor: dict, evaluation_id: UUID) -> StaffEvaluation:
    _staff_role(actor)
    row = _get_record(conn, evaluation_id)
    _authorize_application(conn, actor, row["application_id"])
    return _staff_model(row)


def _new_generation(
    conn: Connection, *, actor: dict, evaluation_id: UUID, settings: Settings, expected: str,
) -> tuple[StaffEvaluation, bool]:
    _staff_role(actor)
    with conn.transaction():
        row = _get_record(conn, evaluation_id)
        attempt = _authorize_application(conn, actor, row["application_id"])
        conn.execute("SELECT id FROM interview_attempt WHERE id = %s FOR UPDATE", (attempt["attempt_id"],))
        row = _get_record(conn, evaluation_id, lock=True)
        latest = _latest(conn, attempt["attempt_id"])
        if latest["evaluation_id"] != evaluation_id:
            raise AppError("INTERVIEW_EVALUATION_CHANGED", "A newer evaluation generation exists.", 409)
        if latest["status"] != expected:
            raise AppError("INTERVIEW_EVALUATION_STATE_CONFLICT", "The evaluation is not in a retryable state.", 409)
        created = _create_generation(
            conn, attempt["attempt_id"], actor["id"], latest["generation"] + 1, settings.llm_model,
        )
        return _staff_model(created), True


def retry_failed(
    conn: Connection, *, actor: dict, evaluation_id: UUID, settings: Settings,
) -> tuple[StaffEvaluation, bool]:
    return _new_generation(conn, actor=actor, evaluation_id=evaluation_id, settings=settings, expected="failed")


def regenerate(
    conn: Connection, *, actor: dict, evaluation_id: UUID, settings: Settings,
) -> tuple[StaffEvaluation, bool]:
    return _new_generation(conn, actor=actor, evaluation_id=evaluation_id, settings=settings, expected="completed")


def mark_reviewed(conn: Connection, *, actor: dict, evaluation_id: UUID) -> StaffEvaluation:
    reviewer_id = actor.get("id")
    if not isinstance(reviewer_id, int):
        raise AppError("FORBIDDEN", "Staff access is required.", 403)
    with conn.transaction():
        _staff_role(actor)
        row = _get_record(conn, evaluation_id, lock=True)
        _authorize_application(conn, actor, row["application_id"])
        if row["status"] != "completed":
            raise AppError("INTERVIEW_EVALUATION_NOT_COMPLETE", "Only a completed evaluation can be reviewed.", 409)
        conn.execute(
            """INSERT INTO interview_evaluation_review (id, evaluation_id, reviewer_id)
               VALUES (%s, %s, %s) ON CONFLICT (evaluation_id, reviewer_id) DO NOTHING""",
            (uuid4(), evaluation_id, reviewer_id),
        )
        return _staff_model(_get_record(conn, evaluation_id))


def list_admin(conn: Connection, *, status: str | None, limit: int, offset: int) -> EvaluationList:
    where = "WHERE (%s::text IS NULL OR e.status = %s)"
    count = conn.execute(
        "SELECT count(*) AS total FROM interview_evaluation e " + where,
        (status, status),
    ).fetchone()["total"]
    rows = conn.execute(
        _STAFF_REPORT.replace("e.report,", "NULL::jsonb AS report,")
        + " " + where + " ORDER BY e.requested_at DESC, e.id LIMIT %s OFFSET %s",
        (status, status, limit, offset),
    ).fetchall()
    return EvaluationList(items=[StaffEvaluationListItem(
        evaluation_id=row["evaluation_id"], attempt_id=row["attempt_id"], application_id=row["application_id"],
        candidate_id=row["candidate_id"], candidate_name=row["candidate_name"],
        institution_code=row["institution_code"], generation=row["generation"], status=row["status"],
        requested_at=row["requested_at"], completed_at=row["completed_at"],
        reviewed_by=row["reviewed_by"], reviewed_at=row["reviewed_at"],
    ) for row in rows], total=count)


def get_candidate_report(conn: Connection, *, actor: dict, application_id: int) -> CandidateInterviewEvaluation:
    candidate_id = _candidate_id(actor)
    row = conn.execute(
        _STAFF_REPORT + " WHERE a.id = %s AND a.user_id = %s ORDER BY e.generation DESC LIMIT 1",
        (application_id, candidate_id),
    ).fetchone()
    if row is None or row["status"] != "completed" or row["report"] is None:
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The completed evaluation was not found.", 404)
    report = _validated_report(row["report"])
    if report is None:
        raise AppError("INTERVIEW_EVALUATION_NOT_FOUND", "The completed evaluation was not found.", 404)
    return CandidateInterviewEvaluation(
        evaluation_id=row["evaluation_id"], attempt_id=row["attempt_id"], application_id=application_id,
        generation=row["generation"], completed_at=row["completed_at"],
        question_results=[CandidateQuestionResult(
            sequence=item.sequence, earned_points=item.earned_points, max_points=item.max_points,
            status=item.status, feedback=item.feedback,
        ) for item in report.question_results],
        level_summary=report.summary.level_summary,
        strengths=[item.text for item in report.summary.strengths],
        difficulties=[item.text for item in report.summary.difficulties],
        motivation_observations=[item.text for item in report.summary.motivation_observations],
        support_suggestions=[item.text for item in report.summary.support_suggestions],
    )


def _load_turns(conn: Connection, attempt_id: UUID) -> tuple[int, list[tuple[dict, object]]]:
    attempt = conn.execute(
        """SELECT ia.application_id, ia.status FROM interview_attempt ia WHERE ia.id = %s""", (attempt_id,),
    ).fetchone()
    if attempt is None or attempt["status"] != "completed":
        raise AppError("INTERVIEW_NOT_COMPLETE", "Only a completed interview can be evaluated.", 409)
    rows = conn.execute(
        """SELECT id, sequence_number, question_id, question_version, answer
           FROM interview_turn WHERE attempt_id = %s ORDER BY sequence_number""", (attempt_id,),
    ).fetchall()
    if not rows:
        raise AppError("INTERVIEW_EVALUATION_INPUT_INVALID", "The interview has no persisted turns.", 409)
    turns = [(row, interview_questions.get_question_version(conn, row["question_id"], row["question_version"]))
             for row in rows]
    return attempt["application_id"], turns


def claim_next(conn: Connection) -> tuple[UUID, UUID] | None:
    with conn.transaction():
        row = conn.execute(
            """SELECT id FROM interview_evaluation WHERE status = 'pending'
               ORDER BY requested_at, id LIMIT 1 FOR UPDATE SKIP LOCKED""",
        ).fetchone()
        if row is None:
            return None
        token = uuid4()
        claimed = conn.execute(
            """UPDATE interview_evaluation SET status = 'running', started_at = statement_timestamp(),
                      claim_token = %s WHERE id = %s AND status = 'pending'
               RETURNING id, attempt_id""",
            (token, row["id"]),
        ).fetchone()
        return (claimed["id"], token) if claimed else None


def _finish(conn: Connection, evaluation_id: UUID, token: UUID, *, report: InterviewEvaluationReport | None,
            failure_code: str | None) -> bool:
    status = "completed" if report is not None else "failed"
    with conn.transaction():
        result = conn.execute(
            """UPDATE interview_evaluation
               SET status = %s, completed_at = statement_timestamp(), claim_token = NULL,
                   report = %s, failure_code = %s
               WHERE id = %s AND status = 'running' AND claim_token = %s RETURNING id""",
            (status, Jsonb(report.model_dump(mode="json")) if report is not None else None,
             failure_code, evaluation_id, token),
        ).fetchone()
        return result is not None


def process_one(conn: Connection, settings: Settings, model: OllamaChatModel | None = None) -> UUID | None:
    claimed = claim_next(conn)
    if claimed is None:
        return None
    evaluation_id, token = claimed
    record = _get_record(conn, evaluation_id)
    evaluator = model or OllamaChatModel(settings)
    try:
        application_id, turns = _load_turns(conn, record["attempt_id"])
        report = interview_evaluator.evaluate(
            attempt_id=record["attempt_id"], application_id=application_id, generation=record["generation"],
            turns=turns, model=evaluator, settings=settings,
        )
    except AppError as error:
        _finish(conn, evaluation_id, token, report=None, failure_code=error.code)
        return evaluation_id
    except Exception:
        _finish(conn, evaluation_id, token, report=None, failure_code="EVALUATOR_FAILED")
        return evaluation_id
    _finish(conn, evaluation_id, token, report=report, failure_code=None)
    return evaluation_id


def requeue_stale(conn: Connection, *, older_than_minutes: float = 30) -> list[UUID]:
    if older_than_minutes <= 0:
        raise ValueError("older_than_minutes must be positive")
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=older_than_minutes)
    with conn.transaction():
        rows = conn.execute(
            """UPDATE interview_evaluation SET status = 'pending', claim_token = NULL, started_at = NULL
               WHERE status = 'running' AND started_at < %s RETURNING id""", (cutoff,),
        ).fetchall()
        return [row["id"] for row in rows]


def run_pending(conn: Connection, settings: Settings, *, max_evaluations: int = 20) -> list[UUID]:
    if max_evaluations < 1:
        raise ValueError("max_evaluations must be positive")
    processed = []
    while len(processed) < max_evaluations:
        evaluation_id = process_one(conn, settings)
        if evaluation_id is None:
            break
        processed.append(evaluation_id)
    return processed
