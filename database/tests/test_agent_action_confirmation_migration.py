from io import StringIO
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import psycopg
import pytest

from test_role_simplification import db, pytestmark as local_only  # noqa: F401


def test_agent_action_migration_is_additive_offline(monkeypatch):
    import dotenv

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@invalid/offline")
    output = StringIO()
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"), output_buffer=output)
    command.upgrade(config, "0018_equivalence_report:0019_agent_action_confirmation", sql=True)
    sql = output.getvalue()
    assert "CREATE TABLE agent_action_confirmation" in sql
    assert "agent_action_one_pending_idx" in sql
    assert "conversation_message_action_scope_key" in sql
    assert "0019_agent_action_confirmation" in sql
    assert "UPDATE conversation_message" not in sql


@local_only
def test_migration_preserves_history_and_enforces_scope(db):
    conn, upgrade = db
    upgrade("0018_equivalence_report")
    user1, user2 = [conn.execute("INSERT INTO app_user(email, full_name, role) VALUES (%s, 'Fixture', 'candidate') RETURNING id",
                                 (f"{uuid4()}@example.test",)).fetchone()[0] for _ in range(2)]
    session1, session2, visitor, convo1, convo2, message1, message2, message3 = [uuid4() for _ in range(8)]
    for session, user in ((session1, user1), (session2, user2)):
        conn.execute("INSERT INTO account_session(id,user_id,refresh_token_hash,expires_at) VALUES (%s,%s,%s,now()+interval '1 hour')",
                     (session, user, uuid4().hex))
    conn.execute("""INSERT INTO visitor_session(id,created_at,last_activity_at,idle_expires_at,absolute_expires_at,refresh_token_hash)
                 VALUES (%s,now(),now(),now()+interval '30 minutes',now()+interval '1 day',%s)""", (visitor, uuid4().hex))
    for conv, user in ((convo1, user1), (convo2, user2)):
        conn.execute("INSERT INTO conversation(id,visitor_session_id,user_id,channel,created_at) VALUES (%s,%s,%s,'text',now())",
                     (conv, visitor, user))
    for msg, conv, role in ((message1, convo1, "user"), (message2, convo1, "assistant"), (message3, convo2, "assistant")):
        conn.execute("INSERT INTO conversation_message(id,conversation_id,role,content,created_at) VALUES (%s,%s,%s,'Fixture',now())",
                     (msg, conv, role))
    upgrade("0019_agent_action_confirmation")
    assert conn.execute("SELECT count(*) FROM conversation_message").fetchone()[0] == 3
    insert = """INSERT INTO agent_action_confirmation(id,actor_user_id,account_session_id,conversation_id,
             proposal_user_message_id,proposal_message_id,tool_name,tool_version,arguments,expected_state,status,created_at,expires_at)
             VALUES (%s,%s,%s,%s,%s,%s,'test_action',1,'{}','{}','pending',now(),now()+interval '10 minutes')"""
    for owner, session, conversation, user_msg, assistant_msg in ((user1, session2, convo1, message1, message2),
            (user2, session2, convo1, message1, message2), (user1, session1, convo1, message1, message3),
            (user1, session1, convo1, message2, message1)):
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            conn.execute(insert, (uuid4(), owner, session, conversation, user_msg, assistant_msg))
    conn.execute(insert, (uuid4(), user1, session1, convo1, message1, message2))
    next_user, next_assistant = uuid4(), uuid4()
    for msg, role in ((next_user, "user"), (next_assistant, "assistant")):
        conn.execute("INSERT INTO conversation_message(id,conversation_id,role,content,created_at) VALUES (%s,%s,%s,'Fixture',now())",
                     (msg, convo1, role))
    with pytest.raises(psycopg.errors.UniqueViolation) as error:
        conn.execute(insert, (uuid4(), user1, session1, convo1, next_user, next_assistant))
    assert error.value.diag.constraint_name == "agent_action_one_pending_idx"
