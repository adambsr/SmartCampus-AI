"""Owned conversations and atomic grounded text exchanges."""

from datetime import datetime, timedelta, timezone
import re
from threading import BoundedSemaphore
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.core.config import Settings
from app.core.errors import AppError
from app.db.session import POOL_MAX_SIZE, require_idle_connection
from app.schemas.agent_actions import PreparedAction
from app.schemas.guided_actions import GuidedAnswer
from app.schemas.grounded_answer import GroundedAnswer
from app.services import agent, agent_actions, agent_policy, agent_security, conversation_sources


_generation_slots = BoundedSemaphore(POOL_MAX_SIZE - 1)
_EMAIL = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.I)
_PHONE = re.compile(r"(?<!\w)(?:\+216\s*)?[2-9]\d{7}(?!\w)")
_SECRET_LINE = re.compile(r"(?im)^.*\b(?:password|mot de passe|access.token|refresh.token|api.key|secret)\b.*$")


def _model_safe_text(value: str) -> str:
    """Keep obvious credentials and contact values out of model prompts and history."""
    return _PHONE.sub("[coordonnée masquée]", _EMAIL.sub("[courriel masqué]",
                      _SECRET_LINE.sub("[information privée masquée]", value)))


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

    return {**row, "messages": list_messages(conn, conversation_id)}


def list_messages(conn: Connection, conversation_id: UUID) -> list[dict[str, Any]]:
    messages = conn.execute(
        """SELECT id, role, content, language, created_at, grounding
           FROM conversation_message
           WHERE conversation_id = %s
           ORDER BY created_at ASC, id ASC""",
        (conversation_id,),
    ).fetchall()
    documents = conversation_sources.current_documents(conn, {
        source["document_id"]
        for message in messages
        for source in (message.get("grounding") or {}).get("sources", ())
        if source["source_url"]
    })
    return [_with_visible_source_urls(message, documents) for message in messages]


def _with_visible_source_urls(message: dict, documents: dict) -> dict:
    grounding = message.get("grounding")
    if grounding is None:
        return message
    return {
        **message,
        "grounding": {
            **grounding,
            "sources": [
                {**source, "source_url": conversation_sources.visible_source_url(source, documents)}
                for source in grounding["sources"]
            ],
        },
    }


def ensure_active_conversation(
    conn: Connection, *, conversation_id: UUID, owner_id: UUID | int, lock: bool = False
) -> None:
    query = "SELECT status FROM conversation WHERE id = %s"
    if isinstance(owner_id, UUID):
        query += " AND visitor_session_id = %s AND user_id IS NULL"
    else:
        query += " AND user_id = %s"
    if lock:
        query += " FOR UPDATE"
    conversation = conn.execute(query, (conversation_id, owner_id)).fetchone()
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
        """SELECT id, role, content, created_at, grounding FROM conversation_message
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
    grounding: dict | None = None,
) -> dict[str, Any]:
    metadata = Jsonb(grounding) if grounding is not None else None
    return conn.execute(
        """INSERT INTO conversation_message
           (id, conversation_id, role, content, language, created_at, grounding)
           VALUES (%s, %s, %s, %s, %s, %s, %s)
           RETURNING id, role, content, language, created_at, grounding""",
        (uuid4(), conversation_id, role, content, language, created_at, metadata),
    ).fetchone()


def save_exchange(
    conn: Connection,
    *,
    conversation_id: UUID,
    owner_id: UUID | int,
    content: str,
    language: str | None,
    answer: GroundedAnswer | str,
    expected_latest_message: UUID | None,
) -> dict[str, Any]:
    ensure_active_conversation(
        conn, conversation_id=conversation_id, owner_id=owner_id, lock=True
    )
    latest = next(iter(recent_messages(conn, conversation_id=conversation_id, limit=1)), None)
    if (latest["id"] if latest else None) != expected_latest_message:
        raise AppError(
            "CONVERSATION_CHANGED", "A new reply was saved while you waited. Send your message again.", 409
        )
    sources = [] if isinstance(answer, str) else answer.sources
    documents = conversation_sources.lock_current_sources(conn, sources)
    grounding = None if isinstance(answer, str) else {
        "status": answer.status,
        "sources": [
            {**source.model_dump(), "source_url": conversation_sources.public_source_url(source.source_url)}
            for source in answer.sources
        ],
    }
    created_at = _now()
    if latest:
        created_at = max(created_at, latest["created_at"] + timedelta(microseconds=1))
    return {
        "user_message": _insert_message(
            conn, conversation_id=conversation_id, role="user", content=content,
            language=language, created_at=created_at,
        ),
        "assistant_message": _with_visible_source_urls(
            _insert_message(
                conn, conversation_id=conversation_id, role="assistant", content=answer if isinstance(answer, str) else answer.answer,
                language=None, created_at=created_at + timedelta(microseconds=1), grounding=grounding,
            ),
            documents,
        ),
    }


def send_message(
    pool: ConnectionPool,
    *,
    authenticate: agent_security.Authenticate,
    conversation_id: UUID,
    content: str,
    language: str | None,
    settings: Settings,
) -> dict[str, Any]:
    with pool.connection() as conn:
        require_idle_connection(conn)
        with conn.transaction():
            actor = authenticate(conn, "read")
            ensure_active_conversation(conn, conversation_id=conversation_id, owner_id=actor.owner_id)
            messages = recent_messages(conn, conversation_id=conversation_id, limit=max(1, settings.llm_history_turns * 2))
            private_ids = agent_actions.private_message_ids(conn, actor) if actor.role == "candidate" else set()
            cited_ids = {
                message["id"]: {source["document_id"] for source in message["grounding"]["sources"]}
                for message in messages if settings.llm_history_turns and message.get("grounding")
            }
            disabled_sources = agent_policy.disabled_source_ids(
                conn, {source_id for ids in cited_ids.values() for source_id in ids},
            )
            private_ids.update(message_id for message_id, ids in cited_ids.items() if ids & disabled_sources)
    latest_id = messages[0]["id"] if messages else None
    history = [
        {
            "role": message["role"],
            "content": _model_safe_text(message["content"]),
            **({"grounding_status": message["grounding"]["status"]} if message.get("grounding") else {}),
        }
        for message in reversed(messages)
        if message["role"] in ("user", "assistant") and message["id"] not in private_ids
    ] if settings.llm_history_turns else []

    if not _generation_slots.acquire(blocking=False):
        raise AppError("GROUNDED_ANSWER_BUSY", "The assistant is busy. Try again shortly.", 503)
    try:
        # SA-54 needs a connection, but SA-46 opens its own transaction for the vector search.
        with pool.connection() as conn:
            require_idle_connection(conn)
            answer = agent.respond(conn, _model_safe_text(content), history=history,
                                   context=agent_security.TurnContext(actor, authenticate))
            require_idle_connection(conn)
    finally:
        _generation_slots.release()

    superseded = []
    try:
        with pool.connection() as conn:
            require_idle_connection(conn)
            with conn.transaction():
                current_actor = authenticate(conn, "write")
                if current_actor != actor:
                    raise AppError("ACTOR_CHANGED", "The authenticated actor has changed.", 403)
                exchange = save_exchange(
                    conn, conversation_id=conversation_id, owner_id=actor.owner_id, content=content,
                    language=language, answer=(answer.preview.recap if isinstance(answer, PreparedAction)
                                               else answer.text if isinstance(answer, GuidedAnswer) else answer),
                    expected_latest_message=latest_id,
                )
                if actor.role == "candidate":
                    superseded = agent_actions.supersede_pending(conn, actor)
                if isinstance(answer, PreparedAction):
                    exchange["assistant_message"]["protected_action"] = agent_actions.persist_proposal(
                        conn, actor, answer, exchange, authenticate)
                elif isinstance(answer, GuidedAnswer) and actor.role == "candidate" and settings.guided_actions_enabled:
                    exchange["assistant_message"]["guided_step"] = (
                        answer.step.model_dump() if answer.step is not None else None)
    except AppError as error:
        if isinstance(answer, PreparedAction):
            agent_security.audit("denied", actor, answer.tool_name, error.code)
        raise
    except Exception:
        if not isinstance(answer, PreparedAction):
            raise
        agent_security.audit("failed", actor, answer.tool_name, "ACTION_PREPARATION_FAILED")
        raise AppError("ACTION_PREPARATION_FAILED", "The action could not be prepared.", 500) from None
    for row in superseded:
        agent_security.audit(row["status"], actor, row["tool_name"], row["outcome_code"], row["id"])
    if isinstance(answer, PreparedAction):
        agent_security.audit("prepared", actor, answer.tool_name,
                             action_id=exchange["assistant_message"]["protected_action"]["id"])
    return exchange
