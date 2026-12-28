"""Visitor conversation API tests using a fake database and chat model."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from types import SimpleNamespace
from psycopg.pq import TransactionStatus
from uuid import UUID, uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.api.v1 import dependencies
from app.core.account_security import issue_access_token
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_db, get_pool
from app.main import app
from app.services import agent, conversation_sources, conversations, grounded_answers, guest_link, visitor_sessions


real_answer_question = agent.respond


class Cursor:
    def __init__(self, row: dict[str, Any] | None = None, rows: list[dict[str, Any]] | None = None):
        self.row = row
        self.rows = rows or []

    def fetchone(self) -> dict[str, Any] | None:
        return self.row

    def fetchall(self) -> list[dict[str, Any]]:
        return self.rows


class FakeConnection:
    def __init__(self, now: datetime):
        self.now = now
        self.sessions: dict[str, dict[str, Any]] = {}
        self.rate_rows: list[tuple[str, datetime]] = []
        self.conversation_rows: dict[str, dict[str, Any]] = {}
        self.message_rows: list[dict[str, Any]] = []
        self.account_rows = {}
        self.documents = {}
        self.chunks = {}
        self.fail_assistant_insert = False
        self.transaction_depth = 0
        self.connection_depth = 0

    @property
    def info(self):
        return SimpleNamespace(transaction_status=TransactionStatus.INTRANS if self.transaction_depth else TransactionStatus.IDLE)

    @contextmanager
    def transaction(self):
        previous_messages = list(self.message_rows)
        self.transaction_depth += 1
        try:
            yield
        except BaseException:
            self.message_rows[:] = previous_messages
            raise
        finally:
            self.transaction_depth -= 1

    @contextmanager
    def connection(self):
        self.connection_depth += 1
        try:
            yield self
        finally:
            self.connection_depth -= 1

    def execute(self, sql: str, params: tuple = ()) -> Cursor:
        query = " ".join(sql.lower().split())
        if "agent_action_confirmation" in query:
            return Cursor(rows=[])
        if query.startswith("select pg_advisory_xact_lock"):
            return Cursor()
        if query.startswith("delete from visitor_session_creation"):
            cutoff = params[0]
            self.rate_rows = [(ip_hash, at) for ip_hash, at in self.rate_rows if at > cutoff]
            return Cursor()
        if query.startswith("select count(*) as count from visitor_session_creation"):
            ip_hash, cutoff = params
            count = sum(1 for value, at in self.rate_rows if value == ip_hash and at > cutoff)
            return Cursor({"count": count})
        if query.startswith("insert into visitor_session ("):
            (
                session_id,
                language,
                created_at,
                last_activity_at,
                idle_expires_at,
                absolute_expires_at,
                refresh_token_hash,
            ) = params
            row = {
                "id": session_id,
                "status": "active",
                "language": language,
                "created_at": created_at,
                "last_activity_at": last_activity_at,
                "idle_expires_at": idle_expires_at,
                "absolute_expires_at": absolute_expires_at,
                "refresh_token_hash": refresh_token_hash,
            }
            self.sessions[str(session_id)] = row
            return Cursor()
        if query.startswith("insert into visitor_session_creation"):
            self.rate_rows.append((params[0], params[1]))
            return Cursor()
        if query.startswith("select * from visitor_session"):
            return Cursor(self.sessions.get(str(params[0])))
        if query.startswith("select status from visitor_session"):
            return Cursor(self.sessions.get(str(params[0])))
        if query.startswith(("select id from app_user where id = %s for share", "select id from app_user where id = %s for update")):
            return Cursor({"id": params[0]})
        if "from account_session s join app_user u" in query:
            return Cursor(self.account_rows.get(params))
        if query.startswith("update visitor_session set status = 'expired'"):
            row = self.sessions.get(str(params[0]))
            if row is not None:
                row["status"] = "expired"
            return Cursor()
        if query.startswith("update visitor_session set last_activity_at = %s"):
            now, idle_expires_at, session_id = params
            row = self.sessions[str(session_id)]
            row["last_activity_at"] = now
            row["idle_expires_at"] = idle_expires_at
            return Cursor()
        if query.startswith("update visitor_session set status = 'linked'"):
            user_id, consented, linked, refresh_hash, session_id = params
            row = self.sessions[str(session_id)]
            row.update(status="linked", linked_user_id=user_id, link_consent_at=consented,
                       linked_at=linked, refresh_token_hash=refresh_hash)
            return Cursor({"id": session_id, "linked_at": linked})
        if query.startswith("update conversation set user_id"):
            user_id, session_id = params
            rows = [
                row for row in self.conversation_rows.values()
                if row["visitor_session_id"] == session_id and row.get("user_id") is None
            ]
            for row in rows:
                row["user_id"] = user_id
            return Cursor(rows=rows)
        if query.startswith("insert into conversation ("):
            conversation_id, session_id, channel, language, created_at = params
            row = {
                "id": conversation_id,
                "visitor_session_id": session_id,
                "channel": channel,
                "language": language,
                "status": "active",
                "created_at": created_at,
            }
            self.conversation_rows[str(conversation_id)] = row
            return Cursor(row)
        if query.startswith("select status from conversation"):
            conversation_id, owner_id = params
            row = self.conversation_rows.get(str(conversation_id))
            field = "visitor_session_id" if isinstance(owner_id, UUID) else "user_id"
            if row is None or row.get(field) != owner_id or ("user_id is null" in query and row.get("user_id") is not None):
                return Cursor()
            return Cursor({"status": row["status"]})
        if query.startswith("select id, visitor_session_id, channel, status, created_at from conversation"):
            conversation_id, owner_id = params
            row = self.conversation_rows.get(str(conversation_id))
            field = "visitor_session_id" if isinstance(owner_id, UUID) else "user_id"
            if row is None or row.get(field) != owner_id or ("user_id is null" in query and row.get("user_id") is not None):
                return Cursor()
            return Cursor(row)
        if query.startswith("select id, role, content, language, created_at, grounding from conversation_message"):
            conversation_id = params[0]
            rows = [
                row for row in self.message_rows if row["conversation_id"] == conversation_id
            ]
            rows.sort(key=lambda row: (row["created_at"], str(row["id"])))
            return Cursor(rows=rows)
        if query.startswith("select id, role, content, created_at, grounding from conversation_message"):
            conversation_id, limit = params
            rows = [row for row in self.message_rows if row["conversation_id"] == conversation_id]
            rows.sort(key=lambda row: (row["created_at"], str(row["id"])), reverse=True)
            return Cursor(rows=rows[:limit])
        if query.startswith("insert into conversation_message"):
            message_id, conversation_id, role, content, language, created_at, grounding = params
            if role == "assistant" and self.fail_assistant_insert:
                raise RuntimeError("private database detail")
            row = {
                "id": message_id,
                "role": role,
                "content": content,
                "language": language,
                "created_at": created_at,
                "conversation_id": conversation_id,
                "grounding": grounding.obj if grounding else None,
            }
            self.message_rows.append(row)
            return Cursor({key: value for key, value in row.items() if key != "conversation_id"})
        if query.startswith("select id, version, source_url from source_document"):
            return Cursor(rows=[
                row for key, row in self.documents.items()
                if key in params[0] and row["publication_status"] == "published" and row["status"] != "archived"
                and ("agent_retrieval_enabled" not in query or row.get("agent_retrieval_enabled", True))
            ])
        if query.startswith("select id from source_document"):
            return Cursor(rows=[
                {"id": key} for key, row in self.documents.items()
                if key in params[0] and not row.get("agent_retrieval_enabled", True)
            ])
        if query.startswith("select disabled_tools from agent_tool_policy"):
            return Cursor({"disabled_tools": []})
        if query.startswith("select id, document_id, document_version from document_chunk"):
            return Cursor(rows=[row for key, row in self.chunks.items() if key in params[0]])
        raise AssertionError(f"Unexpected SQL in fake connection: {query}")


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch):
    now = [datetime.now(timezone.utc)]
    database = FakeConnection(now[0])
    settings = Settings(
        _env_file=None,
        visitor_session_secret=SecretStr("unit-test-secret-value-0123456789abcdef"),
        account_jwt_secret=SecretStr("different-account-test-secret-0123456789"),
    )
    monkeypatch.setattr(visitor_sessions, "get_settings", lambda: settings)
    monkeypatch.setattr(visitor_sessions, "_now", lambda: now[0])
    monkeypatch.setattr(conversations, "_now", lambda: now[0])
    monkeypatch.setattr(dependencies, "get_settings", lambda: settings)
    monkeypatch.setattr(grounded_answers, "get_settings", lambda: settings)
    monkeypatch.setattr(agent, "respond", FakeGroundedAnswers())
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db] = lambda: database
    app.dependency_overrides[get_pool] = lambda: database
    with TestClient(app, client=("203.0.113.10", 12345), raise_server_exceptions=False) as client:
        yield client, database, now
    app.dependency_overrides.clear()


class FakeGroundedAnswers:
    def __init__(self) -> None:
        self.requests = []
        self.error: AppError | None = None

    def __call__(self, conn, question, *, history=(), context=None):
        assert conn.transaction_depth == 0
        assert conn.connection_depth == 1
        self.requests.append((question, history))
        if self.error:
            raise self.error
        return grounded_answers.GroundedAnswer(
            status="insufficient_evidence", answer=grounded_answers.NO_EVIDENCE_ANSWER,
        )


def _new_session(client: TestClient) -> dict[str, Any]:
    response = client.post("/api/v1/visitor-sessions", json={"language": "fr"})
    assert response.status_code == 201
    return response.json()


def _headers(session: dict[str, Any]) -> dict[str, str]:
    return {"Authorization": f"Bearer {session['access_token']}"}


def _new_conversation(client: TestClient, session: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        "/api/v1/conversations",
        json={"channel": "text", "language": "tn"},
        headers=_headers(session),
    )
    assert response.status_code == 201
    return response.json()


def _account_token(db, user_id=7, *, role="candidate", issued_at=None):
    at = datetime.now(timezone.utc)
    session_id = uuid4()
    db.account_rows[session_id, user_id] = dict(
        id=user_id, email="candidate@example.test", full_name="Test User", role=role, institution_id=None,
        is_active=True, password_hash="test", revoked_at=None, expires_at=at + timedelta(days=1),
    )
    return {"access_token": issue_access_token(user_id, session_id, app.dependency_overrides[get_settings](), issued_at or at)}


def _post_message(client, path, session, content="Programme Atlas ?"):
    return client.post(f"{path}/messages", headers=_headers(session), json={"content": content, "content_type": "text"})


def _source(db, reference, *, url="https://iit.tn/programmes/atlas"):
    doc_id, chunk_id = 10 + reference, 20 + reference
    db.documents[doc_id] = dict(id=doc_id, version=2, source_url=url, publication_status="published", status="active")
    db.chunks[chunk_id] = dict(id=chunk_id, document_id=doc_id, document_version=2)
    return grounded_answers.GroundedSource(
        reference=reference, chunk_id=chunk_id, document_id=doc_id, document_version=2, title=f"Catalogue {reference}",
        heading_path="Admissions / Calendrier", page_start=2, page_end=3, source_url=url,
    )


def test_create_conversation_requires_valid_visitor_token_and_persists_language(api) -> None:
    client, database, _ = api
    missing = client.post("/api/v1/conversations", json={"channel": "text"})
    invalid = client.post(
        "/api/v1/conversations",
        json={"channel": "text"},
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    session = _new_session(client)
    created = client.post(
        "/api/v1/conversations",
        json={"channel": "text", "language": "tn"},
        headers=_headers(session),
    )

    assert missing.status_code == invalid.status_code == 401
    assert created.status_code == 201
    body = created.json()
    assert body["channel"] == "text"
    assert body["status"] == "active"
    assert body["visitor_session_id"] == session["id"]
    assert body["messages"] == []
    assert database.conversation_rows[body["id"]]["visitor_session_id"] == UUID(session["id"])
    assert database.conversation_rows[body["id"]]["language"] == "tn"


def test_create_conversation_rejects_mismatched_session_id(api) -> None:
    client, _, _ = api
    session = _new_session(client)
    response = client.post(
        "/api/v1/conversations",
        json={"channel": "text", "visitor_session_id": "00000000-0000-0000-0000-000000000001"},
        headers=_headers(session),
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "VISITOR_SESSION_OWNERSHIP_MISMATCH"


def test_expired_visitor_session_cannot_create_conversation(api) -> None:
    client, _, now = api
    session = _new_session(client)
    now[0] += timedelta(minutes=31)
    response = client.post(
        "/api/v1/conversations", json={"channel": "text"}, headers=_headers(session)
    )
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "VISITOR_SESSION_EXPIRED"


@pytest.mark.parametrize(
    "body",
    [
        {"channel": "audio"},
        {"channel": "video"},
        {"channel": "text", "language": "en"},
    ],
)
def test_conversation_creation_rejects_unsupported_channel_or_language(api, body) -> None:
    client, _, _ = api
    session = _new_session(client)
    response = client.post("/api/v1/conversations", json=body, headers=_headers(session))
    assert response.status_code == 422


def test_owner_can_retrieve_history_and_other_session_gets_not_found(api, monkeypatch) -> None:
    client, _, now = api
    model = FakeGroundedAnswers()
    monkeypatch.setattr(agent, "respond", model)
    owner = _new_session(client)
    other = _new_session(client)
    conversation = _new_conversation(client, owner)
    first = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "first", "content_type": "text", "language": "fr"},
        headers=_headers(owner),
    )
    now[0] += timedelta(seconds=1)
    second = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "second", "content_type": "text"},
        headers=_headers(owner),
    )

    assert first.status_code == second.status_code == 201
    assert first.json()["user_message"]["role"] == second.json()["user_message"]["role"] == "user"
    assert first.json()["user_message"]["language"] == "fr"
    assert first.json()["assistant_message"]["role"] == "assistant"
    retrieved = client.get(
        f"/api/v1/conversations/{conversation['id']}", headers=_headers(owner)
    )
    hidden = client.get(
        f"/api/v1/conversations/{conversation['id']}", headers=_headers(other)
    )
    blocked_message = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "should stay private", "content_type": "text"},
        headers=_headers(other),
    )

    assert retrieved.status_code == 200
    assert retrieved.json()["messages"] == [
        first.json()["user_message"], first.json()["assistant_message"],
        second.json()["user_message"], second.json()["assistant_message"],
    ]
    assert hidden.status_code == 404
    assert hidden.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"
    assert blocked_message.status_code == 404
    assert model.requests == [
        ("first", []),
        ("second", [
            {"role": "user", "content": "first"},
            {"role": "assistant", "content": first.json()["assistant_message"]["content"],
             "grounding_status": "insufficient_evidence"},
        ]),
    ]


def test_oversized_message_is_rejected_before_inference(api, monkeypatch) -> None:
    client, db, _ = api
    monkeypatch.setattr(agent, "respond", real_answer_question)
    monkeypatch.setattr(grounded_answers, "retrieve_passages", lambda *args, **kwargs: pytest.fail("Unexpected retrieval"))
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "é" * 4096, "content_type": "text"},
        headers=_headers(session),
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "LLM_INPUT_TOO_LONG"
    assert not db.message_rows


def test_exchange_is_rejected_when_a_concurrent_request_saved_a_reply(api, monkeypatch) -> None:
    client, db, now = api
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    concurrent_message = {
        "id": uuid4(), "role": "assistant", "content": "Réponse concurrente",
        "language": None, "created_at": now[0], "conversation_id": UUID(conversation["id"]),
    }

    def concurrent_answer(conn, question, *, history=(), context=None):
        db.message_rows.append(concurrent_message)
        return FakeGroundedAnswers()(conn, question, history=history)

    monkeypatch.setattr(agent, "respond", concurrent_answer)
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "Bonjour", "content_type": "text"},
        headers=_headers(session),
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONVERSATION_CHANGED"
    assert db.message_rows == [concurrent_message]


@pytest.mark.parametrize(
    ("code", "status"),
    [
        ("LLM_TIMEOUT", 504), ("LLM_UNAVAILABLE", 503), ("LLM_INVALID_RESPONSE", 502),
        ("EMBEDDING_TIMEOUT", 504), ("EMBEDDING_UNAVAILABLE", 503), ("EMBEDDING_INVALID_RESPONSE", 502),
        ("INVALID_QUERY_EMBEDDING", 422),
    ],
)
def test_model_failure_leaves_no_partial_exchange(api, monkeypatch, code, status) -> None:
    client, db, _ = api
    model = FakeGroundedAnswers()
    model.error = AppError(code, "Generation failed.", status)
    monkeypatch.setattr(agent, "respond", model)
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "Bonjour", "content_type": "text"},
        headers=_headers(session),
    )

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert db.message_rows == []


def test_message_creation_requires_token_and_rejects_audio_or_invalid_body(api) -> None:
    client, _, _ = api
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    path = f"/api/v1/conversations/{conversation['id']}/messages"
    missing = client.post(path, json={"content": "hello", "content_type": "text"})
    audio = client.post(
        path,
        json={"content": "", "content_type": "audio_reference", "audio_reference": "00000000-0000-0000-0000-000000000001"},
        headers=_headers(session),
    )
    empty = client.post(
        path,
        json={"content": "", "content_type": "text"},
        headers=_headers(session),
    )

    assert missing.status_code == 401
    assert audio.status_code == empty.status_code == 422


def test_message_creation_rejects_audio_reference_extra_on_text_message(api) -> None:
    client, _, _ = api
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={
            "content": "hello",
            "content_type": "text",
            "audio_reference": "00000000-0000-0000-0000-000000000001",
        },
        headers=_headers(session),
    )
    assert response.status_code == 422


def test_message_creation_rejects_closed_conversation(api) -> None:
    client, database, _ = api
    session = _new_session(client)
    conversation = _new_conversation(client, session)
    database.conversation_rows[conversation["id"]]["status"] = "closed"
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"content": "hello", "content_type": "text"},
        headers=_headers(session),
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONVERSATION_CLOSED"


def test_invalid_or_unowned_conversation_cannot_receive_message(api) -> None:
    client, _, _ = api
    session = _new_session(client)
    absent_id = "00000000-0000-0000-0000-000000000001"
    response = client.post(
        f"/api/v1/conversations/{absent_id}/messages",
        json={"content": "hello", "content_type": "text"},
        headers=_headers(session),
    )
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "CONVERSATION_NOT_FOUND"


def test_invalid_conversation_uuid_is_rejected(api) -> None:
    client, _, _ = api
    session = _new_session(client)
    response = client.get("/api/v1/conversations/not-a-uuid", headers=_headers(session))
    assert response.status_code == 422


@pytest.mark.parametrize("candidate", [False, True], ids=["visitor", "candidate"])
@pytest.mark.parametrize(("status", "answer", "references"), [
    ("answered", "Le 14 septembre [3]. Les frais ne sont pas publiés.", (3,)),
    ("insufficient_evidence", "Les dates divergent [3] [1].", (3, 1)),
    ("insufficient_evidence", "Les documents ne permettent pas de répondre.", ()),
    ("clarification_needed", "Quelle formation vous intéresse ?", ()),
])
def test_grounded_exchange_serializes_and_reloads(api, monkeypatch, candidate, status, answer, references):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    identity = _account_token(db) if candidate else visitor
    if candidate:
        db.conversation_rows[conversation["id"]]["user_id"] = 7
    prefix = "/api/v1/candidates/me" if candidate else "/api/v1"
    path = f"{prefix}/conversations/{conversation['id']}"
    sources = [_source(db, reference, url=None if reference == 1 else "https://iit.tn/atlas") for reference in references]
    result = grounded_answers.GroundedAnswer(status=status, answer=answer, sources=sources)

    def grounded(conn, question, *, history=(), context=None):
        assert conn.connection_depth == 1 and conn.transaction_depth == 0
        assert question == "Programme Atlas ?" and not history
        return result

    monkeypatch.setattr(agent, "respond", grounded)
    response = _post_message(client, path, identity)
    assert response.status_code == 201, response.json()
    messages = response.json()
    assert messages["user_message"]["grounding"] is None
    assert messages["assistant_message"]["content"] == answer
    assert messages["assistant_message"]["grounding"] == {
        "status": status, "sources": [source.model_dump() for source in sources],
    }
    assert client.get(path, headers=_headers(identity)).json()["messages"] == list(messages.values())


def test_source_snapshot_survives_transfer_and_reindexing(api, monkeypatch):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    candidate = _account_token(db)
    source = _source(db, 3)
    answer = grounded_answers.GroundedAnswer(status="answered", answer="Le 14 septembre [3].", sources=[source])
    monkeypatch.setattr(agent, "respond", lambda *args, **kwargs: answer)
    visitor_path = f"/api/v1/conversations/{conversation['id']}"
    assert _post_message(client, visitor_path, visitor).status_code == 201
    linked = client.post(
        f"/api/v1/visitor-sessions/{visitor['id']}/link", json={"consent": True},
        headers={**_headers(candidate), "X-Visitor-Session-Token": visitor["access_token"]},
    )
    assert linked.status_code == 200, linked.json()
    assert _post_message(client, visitor_path, visitor).status_code == 410
    candidate_path = f"/api/v1/candidates/me/conversations/{conversation['id']}"

    def read_sources():
        response = client.get(candidate_path, headers=_headers(candidate))
        assert response.status_code == 200, response.json()
        return response.json()["messages"][-1]["grounding"]["sources"]

    db.chunks.clear()
    assert read_sources() == [source.model_dump()]
    db.documents[source.document_id]["publication_status"] = "withdrawn"
    assert read_sources() == [{**source.model_dump(), "source_url": None}]
    assert db.message_rows[-1]["grounding"]["sources"] == [source.model_dump()]


def test_disabled_source_reply_stays_visible_but_is_removed_from_model_history(api, monkeypatch):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    path = f"/api/v1/conversations/{conversation['id']}"
    source = _source(db, 3, url="https://iit.tn/atlas")
    answer = grounded_answers.GroundedAnswer(status="answered", answer="Le 14 septembre [3].", sources=[source])
    monkeypatch.setattr(agent, "respond", lambda *args, **kwargs: answer)
    assert _post_message(client, path, visitor).status_code == 201

    db.documents[source.document_id]["agent_retrieval_enabled"] = False

    def respond(conn, question, *, history, context):
        assert [message["role"] for message in history] == ["user"]
        return "Précisez la formation."

    monkeypatch.setattr(agent, "respond", respond)
    assert _post_message(client, path, visitor).status_code == 201
    messages = client.get(path, headers=_headers(visitor)).json()["messages"]
    assert messages[1]["grounding"]["sources"] == [source.model_dump()]


def test_transfer_during_inference_revokes_visitor_write(api, monkeypatch):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)

    def grounded(conn, question, *, history=(), context=None):
        result = guest_link.link_session(
            conn, session_id=UUID(visitor["id"]), visitor_token=visitor["access_token"], user_id=7,
        )
        assert result["conversation_count"] == 1
        return FakeGroundedAnswers()(conn, question)

    monkeypatch.setattr(agent, "respond", grounded)
    response = _post_message(client, f"/api/v1/conversations/{conversation['id']}", visitor)
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "VISITOR_SESSION_EXPIRED"
    assert not db.message_rows


@pytest.mark.parametrize("change", ["withdrawn", "archived", "version", "chunk"])
def test_ineligible_source_during_generation_prevents_save(api, monkeypatch, change):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    source = _source(db, 1)

    def grounded(conn, question, *, history=(), context=None):
        document = conn.documents[source.document_id]
        if change == "chunk":
            conn.chunks.clear()
        elif change == "version":
            document["version"] += 1
        elif change == "archived":
            document["status"] = "archived"
        else:
            document["publication_status"] = "withdrawn"
        return grounded_answers.GroundedAnswer(status="answered", answer="Le 14 septembre [1].", sources=[source])

    monkeypatch.setattr(agent, "respond", grounded)
    response = _post_message(client, f"/api/v1/conversations/{conversation['id']}", visitor)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "GROUNDED_SOURCES_CHANGED"
    assert not db.message_rows


@pytest.mark.parametrize("role", ["admin", "interviewer", "candidate"])
def test_candidate_post_enforces_real_bearer_scope(api, role):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    db.conversation_rows[conversation["id"]]["user_id"] = 7
    candidate_path = f"/api/v1/candidates/me/conversations/{conversation['id']}"
    other = _account_token(db, user_id=8, role=role)
    assert _post_message(client, candidate_path, other).status_code == (404 if role == "candidate" else 403)
    assert _post_message(client, candidate_path, visitor).status_code == 401
    assert _post_message(client, f"/api/v1/conversations/{conversation['id']}", other).status_code == 401
    expired = _account_token(db, issued_at=datetime.now(timezone.utc) - timedelta(minutes=20))
    assert _post_message(client, candidate_path, expired).status_code == 401
    assert not db.message_rows


@pytest.mark.parametrize(("change", "status", "code"), [
    ("closed", 409, "CONVERSATION_CLOSED"),
    ("revoked", 401, "ACCOUNT_SESSION_INACTIVE"),
    ("message", 409, "CONVERSATION_CHANGED"),
])
def test_candidate_rechecks_state_after_inference(api, monkeypatch, change, status, code):
    client, db, now = api
    conversation = _new_conversation(client, _new_session(client))
    candidate = _account_token(db)
    row = db.conversation_rows[conversation["id"]]
    row["user_id"] = 7

    def grounded(conn, question, *, history=(), context=None):
        assert conn.transaction_depth == 0
        if change == "closed":
            row["status"] = "closed"
        elif change == "revoked":
            next(iter(db.account_rows.values()))["revoked_at"] = now[0]
        else:
            db.message_rows.append(dict(
                id=uuid4(), conversation_id=row["id"], role="user", content="Concurrent", created_at=now[0],
            ))
        return FakeGroundedAnswers()(conn, question)

    monkeypatch.setattr(agent, "respond", grounded)
    response = _post_message(client, f"/api/v1/candidates/me/conversations/{conversation['id']}", candidate)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert len(db.message_rows) == (1 if change == "message" else 0)


@pytest.mark.parametrize("turns", [0, 1])
def test_history_is_bounded_to_owned_chronological_messages(api, monkeypatch, turns):
    client, db, now = api
    visitor = _new_session(client)
    own = _new_conversation(client, visitor)
    other = _new_conversation(client, _new_session(client))
    for index, (conversation, role) in enumerate([
        (own, "user"), (own, "system"), (own, "user"), (other, "user"), (own, "assistant"),
    ]):
        db.message_rows.append(dict(
            id=uuid4(), conversation_id=UUID(conversation["id"]), role=role, content=str(index),
            created_at=now[0] + timedelta(seconds=index),
        ))
    settings = app.dependency_overrides[get_settings]()
    monkeypatch.setattr(settings, "llm_history_turns", turns)
    grounded = FakeGroundedAnswers()
    monkeypatch.setattr(agent, "respond", grounded)
    assert _post_message(client, f"/api/v1/conversations/{own['id']}", visitor).status_code == 201
    expected = [{"role": "user", "content": "2"}, {"role": "assistant", "content": "4"}] if turns else []
    assert grounded.requests == [("Programme Atlas ?", expected)]


def test_whitespace_rolls_back_and_rejects_client_history(api, monkeypatch):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    path = f"/api/v1/conversations/{conversation['id']}"
    monkeypatch.setattr(agent, "respond", real_answer_question)
    monkeypatch.setattr(grounded_answers, "retrieve_passages", lambda *args, **kwargs: pytest.fail("Unexpected retrieval"))
    assert _post_message(client, path, visitor, " \n ").json()["error"]["code"] == "INVALID_QUESTION"
    response = client.post(f"{path}/messages", headers=_headers(visitor),
                           json={"content": "Salut", "content_type": "text", "history": []})
    assert response.status_code == 422
    assert not db.message_rows


def test_insert_failure_rolls_back_and_hides_database_details(api):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    db.fail_assistant_insert = True
    response = _post_message(client, f"/api/v1/conversations/{conversation['id']}", visitor)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_SERVER_ERROR"
    assert "private database detail" not in response.text
    assert not db.message_rows


def test_saturation_releases_generation_capacity(api):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    path = f"/api/v1/conversations/{conversation['id']}"
    for _ in range(4):
        assert conversations._generation_slots.acquire(blocking=False)
    try:
        response = _post_message(client, path, visitor)
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "GROUNDED_ANSWER_BUSY"
        assert not db.message_rows
    finally:
        for _ in range(4):
            conversations._generation_slots.release()
    assert _post_message(client, path, visitor).status_code == 201


@pytest.mark.parametrize("url", [
    "file:///private/catalogue.pdf", "/api/v1/admin/documents/8/file", "javascript:alert(1)",
    "https://user:password@iit.tn/file", "https://localhost/file", "http://127.0.0.1/file",
    "https:iit.tn/file", "https://iit.tn:8443/file", "https://files.internal/file",
])
def test_only_public_document_urls_are_exposed(url):
    assert conversation_sources.public_source_url(url) is None


def test_openapi_describes_text_only_message_response(api) -> None:
    client, _, _ = api
    schema = client.get("/openapi.json").json()
    paths = schema["paths"]
    create = paths["/api/v1/conversations"]["post"]
    message = paths["/api/v1/conversations/{conversation_id}/messages"]["post"]
    components = schema["components"]["schemas"]
    assert components["ConversationCreate"]["properties"]["channel"]["const"] == "text"
    assert (
        components["VisitorTextMessageCreate"]["properties"]["content_type"]["const"]
        == "text"
    )
    assert create["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "/ConversationCreate"
    )
    assert message["responses"]["201"]["content"]["application/json"]["schema"][
        "$ref"
    ].endswith("/MessageExchange")


def test_openapi_agrees_with_documented_grounded_contract(api):
    client, _, _ = api
    generated = client.get("/openapi.json").json()
    root = Path(__file__).resolve().parents[2]
    documented = yaml.safe_load((root / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    for prefix, scheme in [("", "visitorBearer"), ("/candidates/me", "accountBearer")]:
        path = prefix + "/conversations/{conversation_id}/messages"
        generated_post = generated["paths"]["/api/v1" + path]["post"]
        documented_post = documented["paths"][path]["post"]
        assert generated_post["security"] == documented_post["security"] == [{scheme: []}]
        for post in (generated_post, documented_post):
            assert post["requestBody"]["content"]["application/json"]["schema"]["$ref"].endswith("/VisitorTextMessageCreate")
            assert post["responses"]["201"]["content"]["application/json"]["schema"]["$ref"].endswith("/MessageExchange" if scheme == "visitorBearer" else "/CandidateMessageExchange")
            assert {"401", "403", "404", "409", "422", "502", "503", "504"} <= post["responses"].keys()
            assert ("410" in post["responses"]) == (scheme == "visitorBearer")
    for spec in (generated, documented):
        schemas = spec["components"]["schemas"]
        exchange = schemas["MessageExchange"]["properties"]
        assert exchange["assistant_message"]["$ref"].endswith("/GroundedAssistantMessageResponse")
        metadata = schemas["GroundedMessageMetadata"]["properties"]
        assert set(metadata["status"]["enum"]) == {"answered", "insufficient_evidence", "clarification_needed"}
        assert metadata["sources"]["items"]["$ref"].endswith("/GroundedSource")
        assert set(schemas["GroundedSource"]["required"]) == set(grounded_answers.GroundedSource.model_fields)


def test_conversation_schema_declares_owner_and_text_only_constraints() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    sql = (repo_root / "database" / "schema" / "conversations_schema.sql").read_text(
        encoding="utf-8"
    )
    normalized = " ".join(sql.lower().split())
    assert "references visitor_session(id) on delete restrict" in normalized
    assert "check (channel = 'text')" in normalized
    assert "check (role in ('user', 'assistant', 'system'))" in normalized
    assert "on conversation_message (conversation_id, created_at, id)" in normalized


@pytest.mark.parametrize("candidate", [True, False])
def test_plain_reply_is_saved_and_loaded_without_grounding(api, monkeypatch, candidate):
    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    identity = _account_token(db) if candidate else visitor
    if candidate:
        db.conversation_rows[conversation["id"]]["user_id"] = 7
    prefix = "/api/v1/candidates/me" if candidate else "/api/v1"
    path = f"{prefix}/conversations/{conversation['id']}"
    monkeypatch.setattr(agent, "respond", lambda *args, **kwargs: "Bienvenue !")
    result = _post_message(client, path, identity, "Bonjour")
    assert result.status_code == 201
    answer = result.json()["assistant_message"]
    assert answer["grounding"] is None and answer["content"] == "Bienvenue !"
    assert client.get(path, headers=_headers(identity)).json()["messages"][-1] == answer


@pytest.mark.parametrize("candidate", [True, False])
def test_catalogue_reply_persists_verified_link_as_content(api, monkeypatch, candidate):
    pytest.importorskip("app.schemas.agent_tools", reason="SA-65/66 is required for catalogue integration tests")
    from langchain_core.messages import AIMessage

    from app.schemas.agent_tools import ToolResult, ToolSource
    from app.services import catalogue_agent

    client, db, _ = api
    visitor = _new_session(client)
    conversation = _new_conversation(client, visitor)
    identity = _account_token(db) if candidate else visitor
    if candidate:
        db.conversation_rows[conversation["id"]]["user_id"] = 7
    prefix = "/api/v1/candidates/me" if candidate else "/api/v1"
    path = f"{prefix}/conversations/{conversation['id']}"
    settings = Settings(_env_file=None, llm_context_tokens=32768)
    replies = iter([
        AIMessage(content="", tool_calls=[{"name": "get_program", "args": {"program_code": "IIT-LIC-INFO"},
                                           "id": "tool-1"}]),
        AIMessage(content="Voici la fiche de la formation."),
    ])
    monkeypatch.setattr(catalogue_agent, "_invoke", lambda *args: next(replies))
    monkeypatch.setattr(catalogue_agent.agent_security.catalog_tools, "run_validated_tool", lambda *args: ToolResult(
        tool="get_program", status="ok", message="Fiche officielle.",
        sources=[ToolSource(label="Fiche", url="https://iit.tn/formation/")],
    ))
    monkeypatch.setattr(agent, "respond", lambda conn, question, *, history, context=None: catalogue_agent.respond(
        conn, question, history, settings, None, context=context,
    ))
    response = _post_message(client, path, identity, "Montre-moi la fiche.")
    assert response.status_code == 201
    answer = response.json()["assistant_message"]
    assert answer["content"] == "Voici la fiche de la formation.\n\nhttps://iit.tn/formation/"
    assert answer["grounding"] is None
    assert client.get(path, headers=_headers(identity)).json()["messages"][-1] == answer
