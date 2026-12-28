"""Persist SA-67 agent restrictions without granting new permissions."""

from psycopg import Connection

from app.core.errors import AppError


def disabled_tool_names(conn: Connection, *, lock: bool = False) -> frozenset[str]:
    query = "SELECT disabled_tools FROM agent_tool_policy WHERE singleton"
    if lock:
        # The protected action's outer transaction retains this lock through execution.
        query += " FOR SHARE"
    with conn.transaction():
        row = conn.execute(query).fetchone()
    if row is None:
        raise AppError("AGENT_POLICY_UNAVAILABLE", "The agent tool policy is unavailable.", 503)
    return frozenset(row["disabled_tools"])


def set_tool_enabled(conn: Connection, name: str, *, enabled: bool) -> None:
    # Updating the row serializes concurrent edits and waits for in-flight protected actions.
    with conn.transaction():
        row = conn.execute(
            """UPDATE agent_tool_policy
               SET disabled_tools = CASE WHEN %s THEN array_remove(disabled_tools, %s)
                   WHEN %s = ANY(disabled_tools) THEN disabled_tools
                   ELSE array_append(disabled_tools, %s) END
               WHERE singleton
               RETURNING singleton""",
            (enabled, name, name, name),
        ).fetchone()
        if row is None:
            raise AppError("AGENT_POLICY_UNAVAILABLE", "The agent tool policy is unavailable.", 503)


_SOURCE_FIELDS = """id AS document_id, title,
    (publication_status = 'published' AND status <> 'archived') AS published,
    agent_retrieval_enabled AS enabled"""


def list_sources(conn: Connection, *, limit: int, offset: int) -> list[dict]:
    return conn.execute(
        f"SELECT {_SOURCE_FIELDS} FROM source_document ORDER BY id LIMIT %s OFFSET %s",
        (limit, offset),
    ).fetchall()


def set_source_enabled(conn: Connection, document_id: int, *, enabled: bool, actor_id: int) -> dict:
    with conn.transaction():
        row = conn.execute(
            f"""UPDATE source_document SET agent_retrieval_enabled = %s, updated_by = %s, updated_at = now()
                WHERE id = %s RETURNING {_SOURCE_FIELDS}""",
            (enabled, actor_id, document_id),
        ).fetchone()
        if row is None:
            raise AppError("DOCUMENT_NOT_FOUND", "The requested document does not exist.", 404)
        return row


def disabled_source_ids(conn: Connection, document_ids: set[int]) -> set[int]:
    if not document_ids:
        return set()
    rows = conn.execute(
        "SELECT id FROM source_document WHERE id = ANY(%s) AND NOT agent_retrieval_enabled",
        (sorted(document_ids),),
    ).fetchall()
    return {row["id"] for row in rows}
