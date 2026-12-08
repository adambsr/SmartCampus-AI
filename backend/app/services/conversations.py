"""Visitor-owned conversations and text messages (SA-26)."""

from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection

from app.core.errors import AppError


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _not_found() -> AppError:
    return AppError(
        code="CONVERSATION_NOT_FOUND",
        message="The conversation was not found.",
        status_code=404,
    )


def create_conversation(
    conn: Connection,
    *,
    visitor_session_id: UUID,
    channel: str,
    language: str | None,
    now: datetime | None = None,
) -> dict[str, Any]:
    conversation_id = uuid4()
    row = conn.execute(
        """INSERT INTO conversation
           (id, visitor_session_id, channel, language, created_at)
           VALUES (%s, %s, %s, %s, %s)
           RETURNING id, visitor_session_id, channel, status, created_at""",
        (conversation_id, visitor_session_id, channel, language, now or _now()),
    ).fetchone()
    return {**row, "messages": []}


def get_conversation(
    conn: Connection, *, conversation_id: UUID, visitor_session_id: UUID
) -> dict[str, Any]:
    row = conn.execute(
        """SELECT id, visitor_session_id, channel, status, created_at
           FROM conversation
           WHERE id = %s AND visitor_session_id = %s AND user_id IS NULL""",
        (conversation_id, visitor_session_id),
    ).fetchone()
    if row is None:
        raise _not_found()

    messages = conn.execute(
        """SELECT id, role, content, language, created_at
           FROM conversation_message
           WHERE conversation_id = %s
           ORDER BY created_at ASC, id ASC""",
        (conversation_id,),
    ).fetchall()
    return {**row, "messages": messages}


def ensure_active_conversation(
    conn: Connection, *, conversation_id: UUID, visitor_session_id: UUID, lock: bool = False
) -> None:
    query = """SELECT status FROM conversation
               WHERE id = %s AND visitor_session_id = %s AND user_id IS NULL"""
    if lock:
        query += " FOR UPDATE"
    conversation = conn.execute(query, (conversation_id, visitor_session_id)).fetchone()
    if conversation is None:
        raise _not_found()
    if conversation["status"] != "active":
        raise AppError(
            code="CONVERSATION_CLOSED",
            message="Messages cannot be added to a closed conversation.",
            status_code=409,
        )


def recent_messages(
    conn: Connection, *, conversation_id: UUID, limit: int
) -> list[dict[str, Any]]:
    return conn.execute(
        """SELECT id, role, content, created_at FROM conversation_message
           WHERE conversation_id = %s
           ORDER BY created_at DESC, id DESC LIMIT %s""",
        (conversation_id, limit),
    ).fetchall()


def _insert_message(
    conn: Connection,
    *,
    conversation_id: UUID,
    role: str,
    content: str,
    language: str | None,
    created_at: datetime,
) -> dict[str, Any]:
    return conn.execute(
        """INSERT INTO conversation_message
           (id, conversation_id, role, content, language, created_at)
           VALUES (%s, %s, %s, %s, %s, %s)
           RETURNING id, role, content, language, created_at""",
        (uuid4(), conversation_id, role, content, language, created_at),
    ).fetchone()


def save_exchange(
    conn: Connection,
    *,
    conversation_id: UUID,
    visitor_session_id: UUID,
    content: str,
    language: str | None,
    reply: str,
    expected_latest_message: UUID | None,
) -> dict[str, Any]:
    ensure_active_conversation(
        conn, conversation_id=conversation_id, visitor_session_id=visitor_session_id, lock=True
    )
    latest = next(iter(recent_messages(conn, conversation_id=conversation_id, limit=1)), None)
    if (latest["id"] if latest else None) != expected_latest_message:
        raise AppError(
            "CONVERSATION_CHANGED", "A new reply was saved while you waited. Send your message again.", 409
        )
    created_at = _now()
    if latest:
        created_at = max(created_at, latest["created_at"] + timedelta(microseconds=1))
    return {
        "user_message": _insert_message(
            conn, conversation_id=conversation_id, role="user", content=content,
            language=language, created_at=created_at,
        ),
        "assistant_message": _insert_message(
            conn, conversation_id=conversation_id, role="assistant", content=reply,
            language=None, created_at=created_at + timedelta(microseconds=1),
        ),
    }
