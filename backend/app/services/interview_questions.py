"""Persist SA-78 questions and resolve the exact rubric for an interview turn."""

from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.core.errors import AppError
from app.schemas.interview_question import Difficulty, QuestionContent, QuestionCreate, QuestionRevision, QuestionVersion


def list_questions(
    conn: Connection,
    *,
    program_code: str | None = None,
    difficulty: Difficulty | None = None,
    limit: int = 50,
    offset: int = 0,
) -> list[QuestionVersion]:
    rows = conn.execute(
        """
        SELECT v.*, p.code AS program_code
        FROM interview_question AS q
        JOIN program AS p ON p.id = q.program_id
        CROSS JOIN LATERAL (
            SELECT question_id, version, prompt, difficulty, answer, criteria, created_at
            FROM interview_question_version
            WHERE question_id = q.id
            ORDER BY version DESC
            LIMIT 1
        ) AS v
        WHERE (%s::text IS NULL OR p.code = %s)
          AND (%s::text IS NULL OR v.difficulty = %s)
        ORDER BY p.code, q.id
        LIMIT %s OFFSET %s
        """,
        (program_code, program_code, difficulty, difficulty, limit, offset),
    ).fetchall()
    return [QuestionVersion.model_validate(row) for row in rows]


def get_question_version(conn: Connection, question_id: UUID, version: int | None = None) -> QuestionVersion:
    row = conn.execute(
        """
        SELECT v.*, p.code AS program_code
        FROM interview_question_version AS v
        JOIN interview_question AS q ON q.id = v.question_id
        JOIN program AS p ON p.id = q.program_id
        WHERE v.question_id = %s AND (%s::integer IS NULL OR v.version = %s)
        ORDER BY v.version DESC
        LIMIT 1
        """,
        (question_id, version, version),
    ).fetchone()
    if row is None:
        raise AppError("QUESTION_NOT_FOUND", "The requested question version does not exist.", 404)
    return QuestionVersion.model_validate(row)


def _insert_version(
    conn: Connection,
    question_id: UUID,
    program_code: str,
    version: int,
    data: QuestionContent,
) -> QuestionVersion:
    row = conn.execute(
        """
        INSERT INTO interview_question_version
            (question_id, version, prompt, difficulty, answer, criteria)
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING *
        """,
        (
            question_id,
            version,
            data.prompt,
            data.difficulty,
            Jsonb(data.answer.model_dump(mode="json")),
            Jsonb([criterion.model_dump(mode="json") for criterion in data.criteria]),
        ),
    ).fetchone()
    return QuestionVersion.model_validate({**row, "program_code": program_code})


def create_question(conn: Connection, data: QuestionCreate) -> QuestionVersion:
    question_id = uuid4()
    with conn.transaction():
        inserted = conn.execute(
            """
            INSERT INTO interview_question (id, program_id)
            SELECT %s, id FROM program WHERE code = %s
            RETURNING id
            """,
            (question_id, data.program_code),
        ).fetchone()
        if inserted is None:
            raise AppError("PROGRAM_NOT_FOUND", "The requested program does not exist.", 404)
        return _insert_version(conn, question_id, data.program_code, 1, data)


def revise_question(conn: Connection, question_id: UUID, data: QuestionRevision) -> QuestionVersion:
    with conn.transaction():
        # Serialize revisions of this question before reading its current version.
        conn.execute("SELECT id FROM interview_question WHERE id = %s FOR UPDATE", (question_id,)).fetchone()
        current = get_question_version(conn, question_id)
        if current.version != data.base_version:
            raise AppError("QUESTION_VERSION_CONFLICT", "The question has a newer version.", 409)
        return _insert_version(conn, question_id, current.program_code, current.version + 1, data)
