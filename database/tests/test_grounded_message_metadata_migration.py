from io import StringIO
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import psycopg
from psycopg.types.json import Jsonb
import pytest

from test_role_simplification import db, pytestmark as local_only  # noqa: F401


def test_grounding_revision_generates_additive_sql_without_connecting(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "0015_document_indexing:0016_grounded_message_metadata", sql=True)
    sql = output.getvalue()
    assert "ADD COLUMN grounding JSONB" in sql
    assert "conversation_message_grounding_check" in sql
    assert "0016_grounded_message_metadata" in sql
    assert "UPDATE conversation_message" not in sql


@local_only
def test_grounding_upgrade_preserves_messages_and_constrains_metadata(db):
    conn, upgrade = db
    upgrade("0015_document_indexing")
    session, conversation, legacy, assistant = (uuid4() for _ in range(4))
    conn.execute(
        """INSERT INTO visitor_session
           (id, language, created_at, last_activity_at, idle_expires_at, absolute_expires_at, refresh_token_hash)
           VALUES (%s, 'fr', now(), now(), now() + interval '30 min', now() + interval '1 day', repeat('a', 64))""",
        (session,),
    )
    conn.execute("INSERT INTO conversation (id, visitor_session_id, channel, created_at) VALUES (%s, %s, 'text', now())",
                 (conversation, session))
    conn.execute("INSERT INTO conversation_message VALUES (%s, %s, 'user', 'Ancien message', NULL, now())",
                 (legacy, conversation))
    upgrade("0016_grounded_message_metadata")
    assert conn.execute("SELECT content, grounding FROM conversation_message WHERE id = %s", (legacy,)).fetchone() == (
        "Ancien message", None,
    )
    payload = {"status": "answered", "sources": [{"chunk_id": 999, "document_id": 888, "document_version": 1}]}
    conn.execute("INSERT INTO conversation_message VALUES (%s, %s, 'assistant', 'Réponse [1]', NULL, now(), %s)",
                 (assistant, conversation, Jsonb(payload)))
    assert conn.execute("SELECT grounding FROM conversation_message WHERE id = %s", (assistant,)).fetchone() == (payload,)
    for row_id, invalid in [
        (legacy, payload), (assistant, {"status": "unrecognized", "sources": []}),
        (assistant, {"status": None, "sources": []}), (assistant, {"sources": []}),
        (assistant, {"status": "answered"}), (assistant, {"status": "answered", "sources": {}}),
    ]:
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE conversation_message SET grounding = %s WHERE id = %s", (Jsonb(invalid), row_id))
