"""SA-67 restrictions across the admin API, dispatcher and published corpus."""

from uuid import uuid4

import pytest
from psycopg.errors import LockNotAvailable

from app.core.errors import AppError
from app.schemas.agent_actions import ActorContext
from app.schemas.grounded_answer import GroundedSource
from app.services import agent_policy, agent_security, conversation_sources, document_retrieval
from app.services.vector_store import search_chunks, store_document_chunks
from tests.test_agent_actions_db import actions, app_status, candidate, decision, propose, stored  # noqa: F401
from tests.test_appointments import account, local_api  # noqa: F401
from tests.test_vector_store import MODEL, axis, chunk


URL = "/api/v1/admin/agent-policy"


def test_admin_policy_cancels_pending_actions_and_cannot_override_rollout(actions, monkeypatch):
    api = actions
    _, admin_headers = account(api, "admin")
    _, candidate_headers, path, application_id = candidate(api)
    assert api.client.get(URL + "/tools").status_code == 401
    assert api.client.put(URL + "/tools/test_submit", headers=candidate_headers, json={"enabled": False}).status_code == 403
    assert api.client.put(URL + "/tools/unknown", headers=admin_headers, json={"enabled": True}).status_code == 404

    list_response = api.client.get(URL + "/tools", headers=admin_headers)
    assert list_response.status_code == 200
    assert list_response.headers["cache-control"] == "private, no-store"
    tools = {item["name"]: item for item in list_response.json()["items"]}
    assert tools["test_submit"]["enabled"]
    monkeypatch.setattr(agent_security, "get_settings", lambda: api.settings)
    assert "get_current_interview_question" not in agent_security.enabled_tool_names(api.db)

    action = propose(api, path, candidate_headers, f"submit:{application_id}")
    disabled = api.client.put(URL + "/tools/test_submit", headers=admin_headers, json={"enabled": False})
    assert disabled.status_code == 200 and disabled.json()["enabled"] is False
    refused = decision(api.client, path, candidate_headers, action)
    assert refused.status_code == 403 and refused.json()["error"]["code"] == "TOOL_DENIED"
    assert stored(api, action)["status"] == "cancelled"
    assert app_status(api, application_id) == "draft"

    public_tool = "get_program"
    assert api.client.put(URL + f"/tools/{public_tool}", headers=admin_headers, json={"enabled": "false"}).status_code == 422
    assert api.client.put(URL + f"/tools/{public_tool}", headers=admin_headers, json={"enabled": False}).status_code == 200
    result = agent_security.dispatch(api.db, None, public_tool, {"program_code": "IIT"}, "call", {public_tool}, set())
    assert result.status == "denied"

    api.client.put(URL + "/tools/test_submit", headers=admin_headers, json={"enabled": True}).raise_for_status()
    assert "test_submit" in agent_security.enabled_tool_names(api.db)
    assert public_tool not in agent_security.enabled_tool_names(api.db)
    assert "get_current_interview_question" not in agent_security.enabled_tool_names(api.db)


def test_protected_execution_retains_policy_lock(actions):
    api = actions
    actor = ActorContext("candidate", 1, uuid4(), uuid4())
    with api.connect() as action_conn, api.connect() as admin_conn:
        with action_conn.transaction():
            agent_security.protected_spec(action_conn, actor, "test_submit", 1)
            with pytest.raises(LockNotAvailable), admin_conn.transaction():
                admin_conn.execute("SET LOCAL lock_timeout = '100ms'")
                agent_policy.set_tool_enabled(admin_conn, "test_submit", enabled=False)
        agent_policy.set_tool_enabled(admin_conn, "test_submit", enabled=False)


def test_source_policy_excludes_ranked_passages_scope_and_new_citations(actions, monkeypatch):
    api = actions
    _, headers = account(api, "admin")
    document_id = api.db.execute(
        """INSERT INTO source_document (
               external_id, institution_id, title, document_type, format, publication_status, published_at
           )
           SELECT %s, id, 'Policy fixture', 'tuition_fees', 'pdf', 'published', now()
           FROM institution WHERE code = 'IIT'
           RETURNING id""",
        (str(uuid4()),),
    ).fetchone()["id"]
    store_document_chunks(api.db, document_id=document_id, document_version=1, embedding_model=MODEL, chunks=[
        chunk(0, 1, heading_path="Frais > Robotique anglophone — 2e année — étudiants étrangers — 2026-2027"),
    ])
    url = URL + f"/sources/{document_id}"
    [passage] = search_chunks(api.db, axis(1), institution="IIT")
    source = GroundedSource(
        reference=1, chunk_id=passage["chunk_id"], document_id=document_id, document_version=1,
        title="Policy fixture", heading_path=passage["heading_path"],
        page_start=None, page_end=None, source_url=None,
    )
    query = "Frais de deuxième année en robotique anglophone à l’IIT, étudiant étranger, en 2026-2027 ?"

    def tariff_headings():
        return document_retrieval.applicable_tariff_headings(
            api.db, query, institution="IIT", program_code=None, document_types=("tuition_fees",),
        )

    monkeypatch.setattr(document_retrieval, "get_settings", lambda: api.settings)
    assert tariff_headings()
    response = api.client.put(url, headers=headers, json={"enabled": False})
    assert response.status_code == 200 and response.json()["enabled"] is False
    assert response.json()["published"] is True
    assert response.json() in api.client.get(URL + "/sources", headers=headers).json()["items"]
    assert search_chunks(api.db, axis(1), institution="IIT") == []
    assert tariff_headings() == []
    with api.db.transaction(), pytest.raises(AppError) as error:
        conversation_sources.lock_current_sources(api.db, [source])
    assert error.value.code == "GROUNDED_SOURCES_CHANGED"
    assert document_id in conversation_sources.current_documents(api.db, {document_id})

    api.client.put(url, headers=headers, json={"enabled": True}).raise_for_status()
    [restored] = search_chunks(api.db, axis(1), institution="IIT")
    assert restored["chunk_id"] == passage["chunk_id"]
