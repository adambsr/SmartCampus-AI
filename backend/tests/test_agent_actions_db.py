"""SA-63 end-to-end confirmations on the existing opt-in disposable PostgreSQL fixture."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage
from psycopg.pq import TransactionStatus
from pydantic import BaseModel, ConfigDict, Field

from app.core.account_security import issue_access_token
from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.db.session import get_pool
from app.schemas.agent_actions import ActionOutcome, ActionPreview, PreparedAction
from app.schemas.appointment import AppointmentConfirm
from app.schemas.pre_registration import ApplicationSubmit
from app.services import agent, agent_security, appointments, catalogue_agent, pre_registration
from tests.test_appointments import account, application, local_api, publish, race  # noqa: F401


class ApplicationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: int = Field(gt=0)


class BookingArgs(ApplicationArgs):
    slot_id: int = Field(gt=0)


class ApplicationStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: str


def submission_preview(conn, actor, args, lock):
    pre_registration._owned_application(conn, actor.owner_id, args.application_id, lock=lock)
    detail = pre_registration.get_application(conn, actor=actor.account, application_id=args.application_id)
    if detail.status != "draft" or detail.submission_issues:
        raise AppError("APPLICATION_VALIDATION_FAILED", "Draft is not ready.", 422)
    return ActionPreview(f"Soumettre la candidature {detail.id} pour {detail.program_code}, avec consentement.",
                         detail.model_dump(mode="json"))


def submit(conn, actor, args):
    detail = pre_registration.submit(conn, actor=actor.account, application_id=args.application_id,
                                     request=ApplicationSubmit(consent=True))
    return ActionOutcome(code="APPLICATION_SUBMITTED", resource_kind="application", resource_id=detail.id)


def booking_preview(conn, actor, args, lock):
    row = appointments._owned_application(conn, actor.owner_id, args.application_id, lock=lock)
    appointments._require_bookable(row)
    appointments._validate_slot(conn, slot_id=args.slot_id, institution_id=row["institution_id"], candidate_id=actor.owner_id)
    slot = conn.execute("SELECT starts_at, ends_at FROM appointment_slot WHERE id = %s", (args.slot_id,)).fetchone()
    times = {key: value.isoformat() for key, value in slot.items()}
    return ActionPreview(f"Réserver le créneau {args.slot_id} pour la candidature {args.application_id}, {times['starts_at']}.", times)


def book(conn, actor, args):
    detail, _ = appointments.confirm_appointment(conn, actor=actor.account, application_id=args.application_id,
                                                 request=AppointmentConfirm(slot_id=args.slot_id, confirm=True))
    return ActionOutcome(code="APPOINTMENT_CONFIRMED", resource_kind="appointment", resource_id=detail["id"])


def read_application(conn, actor, args):
    detail = pre_registration.get_application(conn, actor=actor.account, application_id=args.application_id)
    return ApplicationStatus(status=detail.status)


@pytest.fixture
def actions(local_api, monkeypatch):
    from alembic import command
    from alembic.config import Config

    api = local_api
    command.upgrade(Config(str(Path(__file__).resolve().parents[2] / "database/alembic.ini")), "head")
    monkeypatch.setitem(api.app.dependency_overrides, get_settings, lambda: api.settings)

    class Pool:
        def connection(self):
            return api.connect()

    monkeypatch.setitem(api.app.dependency_overrides, get_pool, lambda: Pool())
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", agent_security.ProtectedTool(
        ApplicationArgs, frozenset({"candidate"}), 1, submission_preview, submit))
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_book", agent_security.ProtectedTool(
        BookingArgs, frozenset({"candidate"}), 1, booking_preview, book))
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_read", agent_security.ScopedReadTool(
        ApplicationArgs, frozenset({"candidate"}), ApplicationStatus, "Candidature consultée.", read_application))
    histories = []

    def model(conn, question, *, history, context):
        assert conn.info.transaction_status == TransactionStatus.IDLE
        histories.append(history)
        if question.startswith("submit:"):
            name, args = "test_submit", {"application_id": int(question.split(":")[1])}
        elif question.startswith("book:"):
            _, app_id, slot_id = question.split(":")
            name, args = "test_book", {"application_id": int(app_id), "slot_id": int(slot_id)}
        elif question.startswith("read:"):
            name, args = "test_read", {"application_id": int(question.split(":")[1])}
        else:
            return "Réponse générée, aucune opération vérifiée."
        result = agent_security.dispatch(conn, context, name, args, "synthetic-call", {name}, set())
        assert conn.info.transaction_status == TransactionStatus.IDLE
        return result if isinstance(result, PreparedAction) else result.message

    monkeypatch.setattr(agent, "respond", model)
    api.histories = histories
    return api


def conversation(api, user_id):
    visitor, cid = uuid4(), uuid4()
    api.db.execute("""INSERT INTO visitor_session(id,created_at,last_activity_at,idle_expires_at,absolute_expires_at,refresh_token_hash)
                    VALUES (%s,now(),now(),now()+interval '30 minutes',now()+interval '1 day',%s)""", (visitor, uuid4().hex))
    api.db.execute("INSERT INTO conversation(id,visitor_session_id,user_id,channel,created_at) VALUES (%s,%s,%s,'text',now())",
                   (cid, visitor, user_id))
    return f"/api/v1/candidates/me/conversations/{cid}"


def candidate(api, *, status="draft"):
    user, headers = account(api, "candidate")
    api.db.execute("UPDATE candidate_profile SET current_level = 'bac' WHERE user_id = %s", (user,))
    return user, headers, conversation(api, user), application(api, user, status=status)


def propose(api, path, headers, text):
    response = api.client.post(path + "/messages", headers=headers, json={"content": text, "content_type": "text"})
    assert response.status_code == 201, response.text
    return response.json()["assistant_message"]["protected_action"]


def decision(client, path, headers, action, value="confirm"):
    return client.post(f"{path}/actions/{action['id']}/decision", headers=headers, json={"decision": value})


def stored(api, action):
    return api.db.execute("SELECT * FROM agent_action_confirmation WHERE id = %s", (UUID(action["id"]),)).fetchone()


def app_status(api, app_id):
    return api.db.execute("SELECT status::text AS status FROM application WHERE id = %s", (app_id,)).fetchone()["status"]


def test_confirmation_concurrent_replay_private_history_and_session_binding(actions):
    api = actions
    user, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    assert action["status"] == "pending" and action["can_decide"]
    assert app_status(api, app_id) == "draft"
    assert (stored(api, action)["expires_at"] - stored(api, action)["created_at"]).total_seconds() == 600
    _, stranger = account(api, "candidate")
    assert decision(api.client, path, stranger, action, "cancel").status_code == 404
    sid = uuid4()
    api.db.execute("INSERT INTO account_session(id,user_id,refresh_token_hash,expires_at) VALUES (%s,%s,%s,now()+interval '1 hour')",
                   (sid, user, uuid4().hex))
    different_session = {"Authorization": "Bearer " + issue_access_token(user, sid, api.settings, datetime.now(timezone.utc))}
    assert decision(api.client, path, different_session, action, "cancel").status_code == 404
    assert stored(api, action)["status"] == "pending"
    first, second = race(api, lambda c: decision(c, path, headers, action), lambda c: decision(c, path, headers, action))
    assert sorted([first.status_code, second.status_code]) == [201, 409], (first.text, second.text)
    success = first if first.status_code == 201 else second
    receipt = success.json()["assistant_message"]["protected_action"]
    assert receipt["status"] == "executed" and receipt["outcome"]["resource_id"] == app_id
    assert stored(api, action)["arguments"] is None and app_status(api, app_id) == "submitted"
    assert api.db.execute("SELECT count(*) AS n FROM application_history WHERE application_id=%s AND to_status='submitted'", (app_id,)).fetchone()["n"] == 1
    assert decision(api.client, path, headers, action).status_code == 409
    history = api.client.get(path, headers=headers).json()["messages"]
    assert history[-1]["protected_action"] == receipt
    assert api.client.post(path + "/messages", headers=headers, json={"content": "Merci", "content_type": "text"}).status_code == 201
    assert not api.histories[-1]


def test_cancel_supersede_and_unowned_application(actions):
    api = actions
    _, headers, path, app_id = candidate(api)
    _, _, _, other_id = candidate(api)
    assert propose(api, path, headers, f"submit:{other_id}") is None
    action = propose(api, path, headers, f"submit:{app_id}")
    assert decision(api.client, path, headers, action, "cancel").status_code == 201
    assert stored(api, action)["status"] == "cancelled"
    assert decision(api.client, path, headers, action).status_code == 409
    replacement = propose(api, path, headers, f"submit:{app_id}")
    assert propose(api, path, headers, "oui") is None
    assert stored(api, replacement)["outcome_code"] == "ACTION_SUPERSEDED"
    assert app_status(api, app_id) == "draft"


def test_scoped_read_and_concurrent_cancellation(actions):
    api = actions
    _, headers, path, app_id = candidate(api)
    _, _, _, other_id = candidate(api)
    for resource, expected in ((app_id, "Candidature consultée."), (other_id, "Cet outil est indisponible.")):
        response = api.client.post(path + "/messages", headers=headers, json={"content": f"read:{resource}", "content_type": "text"})
        assert response.json()["assistant_message"]["content"] == expected
    action = propose(api, path, headers, f"submit:{app_id}")
    first, second = race(api, lambda client: decision(client, path, headers, action),
                         lambda client: decision(client, path, headers, action, "cancel"))
    assert sorted([first.status_code, second.status_code]) == [201, 409]
    assert (stored(api, action)["status"], app_status(api, app_id)) in (("executed", "submitted"), ("cancelled", "draft"))


def test_disabled_tool_is_rechecked_before_execution(actions, monkeypatch):
    api = actions
    _, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    monkeypatch.setattr(agent_security, "enabled_tool_names", lambda *_args, **_kwargs: frozenset())
    response = decision(api.client, path, headers, action)
    assert response.status_code == 403
    assert stored(api, action)["status"] == "cancelled" and app_status(api, app_id) == "draft"


def test_tool_disabled_during_business_revalidation(actions, monkeypatch):
    api = actions
    _, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    original = agent_security.SCOPED_TOOLS["test_submit"]

    def disable_during_preview(conn, actor, args, lock):
        preview = original.preview(conn, actor, args, lock)
        monkeypatch.setattr(agent_security, "enabled_tool_names", lambda *_args, **_kwargs: frozenset())
        return preview

    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", replace(original, preview=disable_during_preview))
    response = decision(api.client, path, headers, action)
    assert response.status_code == 403
    assert stored(api, action)["status"] == "cancelled" and app_status(api, app_id) == "draft"


def test_expected_business_failure_rolls_back_and_commits_terminal_state(actions, monkeypatch, caplog):
    api = actions
    _, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")

    def fail(conn, actor, args):
        submit(conn, actor, args)
        raise AppError("TEST_FAILURE", "synthetic-private-value", 409)

    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", replace(agent_security.SCOPED_TOOLS["test_submit"], execute=fail))
    response = decision(api.client, path, headers, action)
    assert response.status_code == 409 and response.json()["error"]["code"] == "TEST_FAILURE"
    assert app_status(api, app_id) == "draft"
    assert stored(api, action)["status"] == "failed" and stored(api, action)["arguments"] is None
    assert "synthetic-private-value" not in response.text and "synthetic-private-value" not in caplog.text
    assert api.client.get(path, headers=headers).json()["messages"][-1]["protected_action"]["status"] == "failed"


def test_unexpected_failure_rolls_back_and_retry_uses_same_confirmation(actions, monkeypatch, caplog):
    api = actions
    _, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    original = agent_security.SCOPED_TOOLS["test_submit"]

    def interrupted(conn, actor, args):
        submit(conn, actor, args)
        raise RuntimeError("synthetic-sensitive-database-detail")

    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", replace(original, execute=interrupted))
    result = decision(api.client, path, headers, action)
    assert result.status_code == 500 and "synthetic-sensitive-database-detail" not in result.text
    assert "synthetic-sensitive-database-detail" not in caplog.text
    assert stored(api, action)["status"] == "pending" and app_status(api, app_id) == "draft"
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", original)
    assert decision(api.client, path, headers, action).status_code == 201
    assert app_status(api, app_id) == "submitted"


def test_generated_prose_never_creates_verified_receipt(actions, monkeypatch):
    api = actions
    _, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    monkeypatch.setattr(agent, "respond", lambda *args, **kwargs: "La candidature a été enregistrée.")
    result = api.client.post(path + "/messages", headers=headers, json={"content": "oui", "content_type": "text"})
    assert result.status_code == 201
    assert result.json()["assistant_message"]["protected_action"] is None
    assert stored(api, action)["status"] == "cancelled" and app_status(api, app_id) == "draft"


@pytest.mark.parametrize("lock_resource", ["account", "confirmation", "application"])
def test_expiry_while_waiting_for_lock(actions, lock_resource):
    api = actions
    user, headers, path, app_id = candidate(api)
    action = propose(api, path, headers, f"submit:{app_id}")
    api.db.execute("UPDATE agent_action_confirmation SET expires_at=clock_timestamp()+interval '2 seconds' WHERE id=%s", (action["id"],))
    with ThreadPoolExecutor(max_workers=1) as executor:
        with api.connect() as blocker:
            if lock_resource == "account":
                blocker.execute("SELECT id FROM app_user WHERE id=%s FOR UPDATE", (user,))
            elif lock_resource == "confirmation":
                blocker.execute("SELECT id FROM agent_action_confirmation WHERE id=%s FOR UPDATE", (action["id"],))
            else:
                blocker.execute("SELECT id FROM application WHERE id=%s FOR UPDATE", (app_id,))
            pid = blocker.info.backend_pid

            def request():
                with TestClient(api.app, raise_server_exceptions=False) as client:
                    return decision(client, path, headers, action)

            future = executor.submit(request)
            deadline = monotonic() + 5
            while not api.db.execute("SELECT EXISTS (SELECT 1 FROM pg_stat_activity WHERE %s=ANY(pg_blocking_pids(pid))) AS waiting", (pid,)).fetchone()["waiting"]:
                assert monotonic() < deadline, "Confirmation did not wait for the expected lock"
                sleep(0.02)
            blocker.execute("SELECT pg_sleep(2.1)")
        result = future.result(timeout=10)
    assert result.status_code == 409 and result.json()["error"]["code"] == "ACTION_EXPIRED", result.text
    assert stored(api, action)["status"] == "expired" and app_status(api, app_id) == "draft"


def test_changed_slot_is_revalidated(actions):
    api = actions
    _, headers, path, app_id = candidate(api, status="submitted")
    _, other_headers, _, other_app = candidate(api, status="submitted")
    _, interviewer = account(api, "interviewer")
    slot = publish(api, interviewer)
    action = propose(api, path, headers, f"book:{app_id}:{slot}")
    response = api.client.post(f"/api/v1/candidates/me/applications/{other_app}/appointment", headers=other_headers,
                               json={"slot_id": slot, "confirm": True})
    assert response.status_code == 201, response.text
    response = decision(api.client, path, headers, action)
    assert response.status_code == 409 and response.json()["error"]["code"] == "SLOT_UNAVAILABLE"
    assert stored(api, action)["status"] == "failed" and app_status(api, app_id) == "submitted"


def test_catalogue_read_releases_real_transaction_before_inference(actions, monkeypatch):
    replies = iter([AIMessage(content="", tool_calls=[{"name": "get_program", "args": {"program_code": "IIT"}, "id": "read-1"}]),
                    AIMessage(content="Voici la formation.")])
    with actions.connect() as conn:
        def invoke(*args):
            assert conn.info.transaction_status == TransactionStatus.IDLE
            return next(replies)
        monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
        response = catalogue_agent.respond(conn, "Fiche IIT", [], Settings(_env_file=None, llm_context_tokens=32768), None)
        assert isinstance(response, str) and "Voici la formation." in response
        assert conn.info.transaction_status == TransactionStatus.IDLE
