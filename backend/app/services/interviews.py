"""Candidate-owned SA-79 interview selection, progression, and answers."""

from random import SystemRandom
from typing import Any
from uuid import uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.core.config import get_settings
from app.core.errors import AppError
from app.schemas.interview import (
    FreeTextSubmission,
    InterviewAnswerRequest,
    InterviewState,
    SingleChoiceSubmission,
)
from app.schemas.interview_question import SingleChoiceAnswer
from app.services import interview_questions, pre_registration

_BANK_PAGE_SIZE = 50
_RANDOM = SystemRandom()


def _candidate_id(actor: dict[str, Any]) -> int:
    if actor.get("role") != "candidate":
        raise AppError("FORBIDDEN", "Candidate access is required.", 403)
    return actor["id"]


def _owned_application(
    conn: Connection, candidate_id: int, application_id: int, *, lock: bool = False,
) -> dict[str, Any]:
    row = conn.execute(
        """SELECT a.id, a.status::text AS status, p.code AS program_code
           FROM application a JOIN program p ON p.id = a.program_id
           WHERE a.id = %s AND a.user_id = %s"""
        + (" FOR UPDATE OF a" if lock else ""),
        (application_id, candidate_id),
    ).fetchone()
    if row is None:
        raise AppError("APPLICATION_NOT_FOUND", "The application was not found.", 404)
    if row["status"] != "interview_scheduled":
        raise AppError("APPLICATION_NOT_ELIGIBLE", "An interview-scheduled application is required.", 409)
    return row


def _all_current_questions(conn: Connection, program_code: str):
    questions = []
    offset = 0
    while True:
        page = interview_questions.list_questions(
            conn, program_code=program_code, limit=_BANK_PAGE_SIZE, offset=offset,
        )
        questions.extend(page)
        if len(page) < _BANK_PAGE_SIZE:
            return questions
        offset += _BANK_PAGE_SIZE


def _question_mix() -> dict[str, int]:
    settings = get_settings()
    mix = {
        "beginner": settings.interview_beginner_question_count,
        "intermediate": settings.interview_intermediate_question_count,
        "advanced": settings.interview_advanced_question_count,
    }
    if sum(mix.values()) != settings.interview_question_count:
        # Settings normally validate this at construction; retain a defensive runtime boundary.
        raise AppError("INTERVIEW_CONFIGURATION_INVALID", "The interview question mix is unavailable.", 503)
    return mix


def _select_questions(conn: Connection, program_code: str):
    mix = _question_mix()
    bank = _all_current_questions(conn, program_code)
    buckets = {difficulty: [] for difficulty in mix}
    for question in bank:
        buckets[question.difficulty].append(question)
    shortages = {difficulty: count - len(buckets[difficulty])
                 for difficulty, count in mix.items() if len(buckets[difficulty]) < count}
    if shortages:
        raise AppError(
            "QUESTION_BANK_INSUFFICIENT",
            "The programme does not have enough current questions for the configured interview.",
            409,
            [{"field": f"questions.{difficulty}", "reason": f"missing_{missing}"}
             for difficulty, missing in shortages.items()],
        )
    selected = []
    for difficulty in ("beginner", "intermediate", "advanced"):
        count = mix[difficulty]
        if count:
            selected.extend(_RANDOM.sample(buckets[difficulty], count))
    return selected


def _state(conn: Connection, application_id: int, attempt_id) -> InterviewState:
    row = conn.execute(
        """SELECT ia.id AS attempt_id, ia.application_id, ia.status,
                  count(t.id) AS total_questions,
                  count(t.id) FILTER (WHERE t.answered_at IS NOT NULL) AS answered_count,
                  (array_agg(t.id ORDER BY t.sequence_number)
                      FILTER (WHERE t.answered_at IS NULL))[1] AS current_turn_id,
                  (array_agg(t.sequence_number ORDER BY t.sequence_number)
                      FILTER (WHERE t.answered_at IS NULL))[1] AS current_turn_number,
                  (array_agg(t.question_id ORDER BY t.sequence_number)
                      FILTER (WHERE t.answered_at IS NULL))[1] AS current_question_id,
                  (array_agg(t.question_version ORDER BY t.sequence_number)
                      FILTER (WHERE t.answered_at IS NULL))[1] AS current_question_version
           FROM interview_attempt ia JOIN interview_turn t ON t.attempt_id = ia.id
           WHERE ia.id = %s AND ia.application_id = %s
           GROUP BY ia.id""",
        (attempt_id, application_id),
    ).fetchone()
    if row is None:
        raise AppError("INTERVIEW_NOT_FOUND", "The interview was not found.", 404)
    current = None
    if row["current_turn_id"] is not None:
        exact = interview_questions.get_question_version(
            conn, row["current_question_id"], row["current_question_version"],
        )
        current = exact.for_candidate()
    return InterviewState(
        attempt_id=row["attempt_id"],
        application_id=row["application_id"],
        status=row["status"],
        answered_count=row["answered_count"],
        total_questions=row["total_questions"],
        current_turn_id=row["current_turn_id"],
        current_turn_number=row["current_turn_number"],
        current_question=current,
    )


def start_or_resume(
    conn: Connection, *, actor: dict[str, Any], application_id: int,
) -> tuple[InterviewState, bool]:
    candidate_id = _candidate_id(actor)
    with conn.transaction():
        pre_registration.lock_candidate(conn, candidate_id)
        application = _owned_application(conn, candidate_id, application_id, lock=True)
        existing = conn.execute(
            "SELECT id FROM interview_attempt WHERE application_id = %s", (application_id,),
        ).fetchone()
        if existing is not None:
            return _state(conn, application_id, existing["id"]), False

        selected = _select_questions(conn, application["program_code"])
        attempt_id = uuid4()
        conn.execute(
            "INSERT INTO interview_attempt (id, application_id) VALUES (%s, %s)",
            (attempt_id, application_id),
        )
        for sequence_number, question in enumerate(selected, start=1):
            conn.execute(
                """INSERT INTO interview_turn
                       (id, attempt_id, sequence_number, question_id, question_version)
                   VALUES (%s, %s, %s, %s, %s)""",
                (uuid4(), attempt_id, sequence_number, question.question_id, question.version),
            )
        return _state(conn, application_id, attempt_id), True


def get_current(
    conn: Connection, *, actor: dict[str, Any], application_id: int,
) -> InterviewState:
    candidate_id = _candidate_id(actor)
    with conn.transaction():
        _owned_application(conn, candidate_id, application_id)
        attempt = conn.execute(
            "SELECT id FROM interview_attempt WHERE application_id = %s", (application_id,),
        ).fetchone()
        if attempt is None:
            raise AppError("INTERVIEW_NOT_FOUND", "The interview has not been started.", 404)
        return _state(conn, application_id, attempt["id"])


def _validate_answer(conn: Connection, question_id, version_number: int, answer) -> dict:
    version = interview_questions.get_question_version(conn, question_id, version_number)
    if isinstance(version.answer, SingleChoiceAnswer):
        if not isinstance(answer, SingleChoiceSubmission):
            raise AppError("ANSWER_TYPE_MISMATCH", "The answer type does not match this question.", 422)
        if answer.option_id not in {option.id for option in version.answer.options}:
            raise AppError("INVALID_ANSWER_OPTION", "The selected option is not available for this question.", 422)
    elif not isinstance(answer, FreeTextSubmission):
        raise AppError("ANSWER_TYPE_MISMATCH", "The answer type does not match this question.", 422)
    return answer.model_dump(mode="json")


def submit_answer(
    conn: Connection, *, actor: dict[str, Any], application_id: int, request: InterviewAnswerRequest,
) -> InterviewState:
    candidate_id = _candidate_id(actor)
    with conn.transaction():
        pre_registration.lock_candidate(conn, candidate_id)
        _owned_application(conn, candidate_id, application_id, lock=True)
        attempt = conn.execute(
            "SELECT id, status FROM interview_attempt WHERE application_id = %s FOR UPDATE",
            (application_id,),
        ).fetchone()
        if attempt is None:
            raise AppError("INTERVIEW_NOT_FOUND", "The interview has not been started.", 404)
        turn = conn.execute(
            """SELECT id, sequence_number, question_id, question_version, answer, answered_at
               FROM interview_turn WHERE id = %s AND attempt_id = %s FOR UPDATE""",
            (request.turn_id, attempt["id"]),
        ).fetchone()
        if turn is None:
            raise AppError("INTERVIEW_TURN_NOT_FOUND", "The interview turn was not found.", 404)
        answer_data = _validate_answer(conn, turn["question_id"], turn["question_version"], request.answer)
        if turn["answered_at"] is not None:
            if turn["answer"] == answer_data:
                return _state(conn, application_id, attempt["id"])
            raise AppError("ANSWER_ALREADY_RECORDED", "A different answer was already recorded for this turn.", 409)

        current = conn.execute(
            """SELECT id FROM interview_turn WHERE attempt_id = %s AND answered_at IS NULL
               ORDER BY sequence_number LIMIT 1""",
            (attempt["id"],),
        ).fetchone()
        if current is None or current["id"] != request.turn_id:
            raise AppError("INTERVIEW_TURN_STALE", "The interview has advanced to another turn.", 409)
        conn.execute(
            """UPDATE interview_turn SET answer = %s, answered_at = statement_timestamp()
               WHERE id = %s AND answered_at IS NULL""",
            (Jsonb(answer_data), request.turn_id),
        )
        remaining = conn.execute(
            "SELECT 1 FROM interview_turn WHERE attempt_id = %s AND answered_at IS NULL LIMIT 1",
            (attempt["id"],),
        ).fetchone()
        if remaining is None:
            conn.execute(
                """UPDATE interview_attempt SET status = 'completed', completed_at = statement_timestamp()
                   WHERE id = %s AND status = 'in_progress'""",
                (attempt["id"],),
            )
        return _state(conn, application_id, attempt["id"])

