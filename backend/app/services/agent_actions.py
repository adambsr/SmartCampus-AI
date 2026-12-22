"""Durable explicit confirmations. All business effects share the receipt transaction."""

import re
from datetime import datetime
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.core.errors import AppError
from app.db.session import require_idle_connection
from app.schemas.agent_actions import ActionOutcome, ActionPreview, ActorContext, PreparedAction, ProtectedActionView
from app.schemas.guided_actions import ActionProposal
from app.services import agent_security


def _clock(conn: Connection) -> datetime:
    return conn.execute("SELECT clock_timestamp() AS now").fetchone()["now"]


def _expired() -> AppError:
    return AppError("ACTION_EXPIRED", "The confirmation has expired. Request a new proposal.", 409)


def _missing() -> AppError:
    return AppError("ACTION_NOT_FOUND", "The confirmation was not found.", 404)


def _view(row: dict, actor: ActorContext, *, active: bool = True) -> dict:
    status = row["status"]
    if status == "pending" and row["expires_at"] <= row["db_now"]:
        status = "expired"
    return ProtectedActionView(
        id=row["id"], tool_name=row["tool_name"], status=status, expires_at=row["expires_at"], recap=row["recap"],
        can_decide=active and status == "pending" and row["account_session_id"] == actor.session_id,
        outcome_code=row.get("outcome_code"), outcome=row.get("outcome"),
    ).model_dump()


def message_metadata(conn: Connection, actor: ActorContext, *, active: bool) -> dict[UUID, dict]:
    rows = conn.execute(
        """SELECT a.id, a.tool_name, a.status, a.expires_at, a.account_session_id,
                  a.proposal_message_id, a.outcome_message_id, a.outcome_code, a.outcome,
                  p.content AS recap, clock_timestamp() AS db_now
           FROM agent_action_confirmation a JOIN conversation_message p ON p.id = a.proposal_message_id
           WHERE a.conversation_id = %s AND a.actor_user_id = %s""",
        (actor.conversation_id, actor.owner_id),
    ).fetchall()
    metadata = {}
    for row in rows:
        view = _view(row, actor, active=active)
        metadata[row["proposal_message_id"]] = view
        if row["outcome_message_id"]:
            metadata[row["outcome_message_id"]] = view
    return metadata


def private_message_ids(conn: Connection, actor: ActorContext) -> set[UUID]:
    rows = conn.execute(
        """SELECT proposal_user_message_id, proposal_message_id, outcome_user_message_id, outcome_message_id
           FROM agent_action_confirmation WHERE conversation_id = %s AND actor_user_id = %s""",
        (actor.conversation_id, actor.owner_id),
    ).fetchall()
    return {message_id for row in rows for message_id in row.values() if message_id is not None}


def supersede_pending(conn: Connection, actor: ActorContext) -> list[dict]:
    """An authenticated owner has committed a newer turn; caller holds its conversation lock."""
    return conn.execute(
        """WITH t AS (SELECT clock_timestamp() AS now)
           UPDATE agent_action_confirmation a SET
               status = CASE WHEN a.expires_at <= t.now THEN 'expired' ELSE 'cancelled' END,
               finished_at = t.now, arguments = NULL, expected_state = NULL,
               outcome_code = CASE WHEN a.expires_at <= t.now THEN 'ACTION_EXPIRED' ELSE 'ACTION_SUPERSEDED' END
           FROM t WHERE a.conversation_id = %s AND a.actor_user_id = %s AND a.status = 'pending'
           RETURNING a.id, a.tool_name, a.status, a.outcome_code""",
        (actor.conversation_id, actor.owner_id),
    ).fetchall()


def persist_proposal(conn: Connection, actor: ActorContext, prepared: PreparedAction, exchange: dict,
                     authenticate: agent_security.Authenticate) -> dict:
    if actor != prepared.actor or actor.role != "candidate":
        raise AppError("TOOL_DENIED", "The protected action is unavailable.", 403)
    try:
        agent_security.revalidate(conn, actor, prepared.tool_name, prepared.tool_version,
                                  prepared.arguments, prepared.preview)
    except AppError as error:
        raise _safe_business_error(error) from None
    if authenticate(conn, "write") != actor:
        raise AppError("ACTOR_CHANGED", "The authenticated actor has changed.", 403)
    row = conn.execute(
        """WITH t AS (SELECT clock_timestamp() AS now)
           INSERT INTO agent_action_confirmation
               (id, actor_user_id, account_session_id, conversation_id, proposal_user_message_id,
                proposal_message_id, tool_name, tool_version, arguments, expected_state, status, created_at, expires_at)
           SELECT %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending', t.now, t.now + interval '10 minutes' FROM t
           RETURNING id, tool_name, status, expires_at, account_session_id, outcome_code, outcome,
                     created_at AS db_now""",
        (uuid4(), actor.owner_id, actor.session_id, actor.conversation_id, exchange["user_message"]["id"],
         exchange["assistant_message"]["id"], prepared.tool_name, prepared.tool_version,
         Jsonb(prepared.arguments), Jsonb(prepared.preview.expected_state)),
    ).fetchone()
    return _view({**row, "recap": prepared.preview.recap}, actor)


def propose(pool: ConnectionPool, authenticate: agent_security.Authenticate,
            conversation_id: UUID, body: ActionProposal) -> dict:
    """Prepare a candidate-supplied operation without sending private inputs to a model."""
    from app.services.conversations import ensure_active_conversation, save_exchange

    name = body.tool_name
    if name not in agent_security.SA76_TOOL_NAMES or name not in agent_security.enabled_tool_names():
        raise AppError("TOOL_DENIED", "The protected action is unavailable.", 403)
    with pool.connection() as conn:
        require_idle_connection(conn)
        with conn.transaction():
            actor = authenticate(conn, "read")
            if actor.role != "candidate" or actor.conversation_id != conversation_id:
                raise AppError("FORBIDDEN", "Candidate access is required.", 403)
            ensure_active_conversation(conn, conversation_id=conversation_id, owner_id=actor.owner_id)
        result = agent_security.dispatch(
            conn, agent_security.TurnContext(actor, authenticate), name,
            body.arguments.model_dump(mode="json", exclude_unset=True), str(uuid4()), {name}, set(),
        )
        if not isinstance(result, PreparedAction):
            status = 403 if result.status == "denied" else 422
            raise AppError(result.error_code or "ACTION_PREPARATION_FAILED",
                           "The action could not be prepared. Refresh the form.", status)
        require_idle_connection(conn)
        with conn.transaction():
            current = authenticate(conn, "write")
            if current != actor:
                raise AppError("ACTOR_CHANGED", "The authenticated actor has changed.", 403)
            exchange = save_exchange(
                conn, conversation_id=conversation_id, owner_id=actor.owner_id,
                content={
                    "create_or_resume_draft": "Je souhaite préparer un brouillon.",
                    "update_application_draft": "Je souhaite modifier mon brouillon.",
                    "submit_application": "Je souhaite soumettre ma candidature après consentement.",
                    "reserve_appointment": "Je souhaite réserver le créneau sélectionné.",
                }[name], language=None, answer=result.preview.recap,
                expected_latest_message=body.expected_latest_message_id,
            )
            superseded = supersede_pending(conn, actor)
            exchange["assistant_message"]["protected_action"] = persist_proposal(
                conn, actor, result, exchange, authenticate)
    for row in superseded:
        agent_security.audit(row["status"], actor, row["tool_name"], row["outcome_code"], row["id"])
    agent_security.audit("prepared", actor, name, action_id=exchange["assistant_message"]["protected_action"]["id"])
    return exchange


def _owned_action(conn: Connection, actor: ActorContext, action_id: UUID) -> dict:
    row = conn.execute(
        """SELECT a.*, p.content AS recap FROM agent_action_confirmation a
           JOIN conversation_message p ON p.id = a.proposal_message_id
           WHERE a.id = %s AND a.conversation_id = %s AND a.actor_user_id = %s AND a.account_session_id = %s
           FOR UPDATE OF a""",
        (action_id, actor.conversation_id, actor.owner_id, actor.session_id),
    ).fetchone()
    if row is None:
        raise _missing()
    return row


def _finish(conn: Connection, row: dict, status: str, code: str, *,
            confirmed_at: datetime | None = None, exchange: dict | None = None,
            outcome: ActionOutcome | None = None) -> dict:
    updated = conn.execute(
        """UPDATE agent_action_confirmation SET status = %s, outcome_code = %s, confirmed_at = %s,
                  finished_at = clock_timestamp(), arguments = NULL, expected_state = NULL,
                  outcome_user_message_id = %s, outcome_message_id = %s, outcome = %s
           WHERE id = %s AND status = 'pending'
           RETURNING id, tool_name, status, expires_at, account_session_id, outcome_code, outcome,
                     finished_at AS db_now""",
        (status, code, confirmed_at, exchange["user_message"]["id"] if exchange else None,
         exchange["assistant_message"]["id"] if exchange else None,
         Jsonb(outcome.model_dump(mode="json")) if outcome else None, row["id"]),
    ).fetchone()
    if updated is None:
        raise AppError("ACTION_REPLAYED", "The confirmation has already been resolved.", 409)
    return {**updated, "recap": row["recap"]}


def _receipt(conn: Connection, actor: ActorContext, row: dict, *, content: str, answer: str) -> dict:
    from app.services.conversations import save_exchange

    return save_exchange(conn, conversation_id=actor.conversation_id, owner_id=actor.owner_id,
                         content=content, language=None, answer=answer, expected_latest_message=row["proposal_message_id"])


def _safe_business_error(error: AppError) -> AppError:
    code = error.code if re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", error.code) else "ACTION_FAILED"
    return AppError(code, "The operation could not be completed. Request a new proposal.", error.status_code)


def _decide_locked(conn: Connection, actor: ActorContext, row: dict, decision: str,
                   authenticate: agent_security.Authenticate) -> tuple[dict, dict | None, AppError | None]:
    from app.services.conversations import recent_messages

    if row["status"] != "pending":
        raise AppError("ACTION_REPLAYED", "The confirmation has already been resolved.", 409)
    now = _clock(conn)
    if now >= row["expires_at"]:
        return _finish(conn, row, "expired", "ACTION_EXPIRED"), None, _expired()
    latest = next(iter(recent_messages(conn, conversation_id=actor.conversation_id, limit=1)), None)
    if latest is None or latest["id"] != row["proposal_message_id"]:
        error = AppError("ACTION_SUPERSEDED", "The conversation has changed. Request a new proposal.", 409)
        return _finish(conn, row, "cancelled", error.code), None, error
    if decision == "cancel":
        exchange = _receipt(conn, actor, row, content="J’annule cette opération.", answer="L’opération a été annulée.")
        return _finish(conn, row, "cancelled", "ACTION_CANCELLED", exchange=exchange), exchange, None

    confirmed_at = now
    try:
        # A savepoint rolls back provisional business effects on expected failures or expiry.
        with conn.transaction():
            tool, arguments = agent_security.revalidate(
                conn, actor, row["tool_name"], row["tool_version"], row["arguments"],
                ActionPreview(row["recap"], row["expected_state"]),
            )
            confirmed_at = _clock(conn)
            if confirmed_at >= row["expires_at"]:
                raise _expired()
            # Recheck the credentials after any business-resource lock wait. The account and
            # session locks are already held in this transaction, so this cannot upgrade them.
            if authenticate(conn, "write") != actor:
                raise AppError("ACTOR_CHANGED", "The authenticated actor has changed.", 403)
            if _clock(conn) >= row["expires_at"]:
                raise _expired()
            result = tool.execute(conn, actor, arguments)
            if not isinstance(result, ActionOutcome):
                raise AppError("ACTION_OUTCOME_INVALID", "The operation result is unavailable.", 500)
            outcome = ActionOutcome.model_validate(result.model_dump())
            if _clock(conn) >= row["expires_at"]:
                raise _expired()
    except AppError as error:
        if error.status_code >= 500 or error.status_code == 401 or error.code == "ACTOR_CHANGED":
            raise _safe_business_error(error) from None
        if error.code == "ACTION_EXPIRED" or _clock(conn) >= row["expires_at"]:
            return _finish(conn, row, "expired", "ACTION_EXPIRED"), None, _expired()
        safe_error = _safe_business_error(error)
        if error.code == "TOOL_DENIED":
            return _finish(conn, row, "cancelled", safe_error.code), None, safe_error
        exchange = _receipt(conn, actor, row, content="Je confirme cette opération.",
                            answer="L’opération n’a pas pu être enregistrée. Une nouvelle proposition est nécessaire.")
        terminal = _finish(conn, row, "failed", safe_error.code, confirmed_at=confirmed_at, exchange=exchange)
        return terminal, exchange, safe_error

    exchange = _receipt(conn, actor, row, content="Je confirme cette opération.",
                        answer=f"L’opération a été enregistrée. Référence : {outcome.resource_id}.")
    terminal = _finish(conn, row, "executed", outcome.code, confirmed_at=confirmed_at, exchange=exchange, outcome=outcome)
    return terminal, exchange, None


def decide(pool: ConnectionPool, authenticate: agent_security.Authenticate, action_id: UUID, decision: str) -> dict:
    from app.services.conversations import ensure_active_conversation

    actor = None
    if decision not in ("confirm", "cancel"):
        raise AppError("INVALID_ACTION_DECISION", "Provide an explicit confirmation or cancellation.", 422)
    try:
        with pool.connection() as conn:
            require_idle_connection(conn)
            with conn.transaction():
                actor = authenticate(conn, "write")
                if actor.role != "candidate":
                    raise AppError("FORBIDDEN", "Candidate access is required.", 403)
                ensure_active_conversation(conn, conversation_id=actor.conversation_id, owner_id=actor.owner_id, lock=True)
                row = _owned_action(conn, actor, action_id)
                terminal, exchange, deferred_error = _decide_locked(conn, actor, row, decision, authenticate)
                if exchange is not None:
                    exchange["assistant_message"]["protected_action"] = _view(terminal, actor)
    except AppError as error:
        agent_security.audit("denied", actor, "unknown", error.code, action_id)
        raise
    except Exception:
        agent_security.audit("failed", actor, "unknown", "ACTION_EXECUTION_FAILED", action_id)
        raise AppError("ACTION_EXECUTION_FAILED", "The operation could not be completed.", 500) from None

    # Leaving both contexts commits the terminal state before an HTTP error is raised.
    if terminal["status"] in ("executed", "failed"):
        agent_security.audit("confirmed", actor, terminal["tool_name"], action_id=action_id)
    agent_security.audit(terminal["status"], actor, terminal["tool_name"], terminal["outcome_code"], action_id)
    if deferred_error is not None:
        raise deferred_error
    return exchange
