"""SA-76 end-to-end business proposals on disposable loopback PostgreSQL."""

from typing import get_args

from app.core.config import get_settings
from app.schemas.account import ApplicationStatus
from app.services import agent_security
from tests.test_agent_actions_db import actions, app_status, candidate, conversation, decision, stored  # noqa: F401
from tests.test_appointments import account, application, local_api, publish, race  # noqa: F401


def enabled(api, monkeypatch):
    api.settings.guided_actions_enabled = True
    monkeypatch.setattr(agent_security, "get_settings", lambda: api.settings)
    api.app.dependency_overrides[get_settings] = lambda: api.settings


def prepare(api, path, headers, name, arguments):
    current = api.client.get(path, headers=headers)
    assert current.status_code == 200, current.text
    messages = current.json()["messages"]
    response = api.client.post(path + "/actions/proposals", headers=headers, json={
        "tool_name": name, "arguments": arguments,
        "expected_latest_message_id": messages[-1]["id"] if messages else None,
    })
    assert response.status_code == 201, response.text
    action = response.json()["assistant_message"]["protected_action"]
    assert action["status"] == "pending" and action["can_decide"]
    return action


def test_draft_update_submission_and_booking_end_to_end(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    user, headers = account(api, "candidate")
    path = conversation(api, user)
    assert api.client.get(path, headers=headers).json()["guided_actions_enabled"] is True

    draft = prepare(api, path, headers, "create_or_resume_draft", {"program_code": "IIT"})
    assert api.db.execute("SELECT count(*) AS n FROM application WHERE user_id=%s", (user,)).fetchone()["n"] == 0
    created = decision(api.client, path, headers, draft)
    assert created.status_code == 201, created.text
    outcome = created.json()["assistant_message"]["protected_action"]["outcome"]
    app_id = outcome["resource_id"]
    assert outcome["effect"] == "created" and outcome["application_status"] == "draft"
    assert app_status(api, app_id) == "draft"

    updated = prepare(api, path, headers, "update_application_draft", {
        "application_id": app_id, "profile": {"current_level": "bac", "bac_section": "Math"},
    })
    assert api.db.execute("SELECT current_level FROM candidate_profile WHERE user_id=%s", (user,)).fetchone()["current_level"] is None
    changed = decision(api.client, path, headers, updated)
    assert changed.status_code == 201, changed.text
    assert changed.json()["assistant_message"]["protected_action"]["outcome"]["effect"] == "updated"

    submitted = prepare(api, path, headers, "submit_application", {"application_id": app_id, "consent": True})
    result = decision(api.client, path, headers, submitted)
    assert result.status_code == 201, result.text
    assert result.json()["assistant_message"]["protected_action"]["outcome"]["application_status"] == "submitted"
    assert app_status(api, app_id) == "submitted"

    _, interviewer = account(api, "interviewer")
    slot_id = publish(api, interviewer)
    booking = prepare(api, path, headers, "reserve_appointment", {"application_id": app_id, "slot_id": slot_id})
    assert api.db.execute("SELECT count(*) AS n FROM appointment WHERE application_id=%s", (app_id,)).fetchone()["n"] == 0
    booked = decision(api.client, path, headers, booking)
    assert booked.status_code == 201, booked.text
    receipt = booked.json()["assistant_message"]["protected_action"]["outcome"]
    assert receipt["resource_kind"] == "appointment" and receipt["effect"] == "created"
    assert receipt["application_status"] == "interview_scheduled"
    assert receipt["appointment_confirmed_at"]
    assert api.db.execute("SELECT count(*) AS n FROM appointment WHERE application_id=%s", (app_id,)).fetchone()["n"] == 1
    assert decision(api.client, path, headers, booking).status_code == 409


def test_changed_complete_profile_and_rollout_disable_block_confirmation(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    user, headers, path, app_id = candidate(api)
    api.db.execute("UPDATE candidate_profile SET bac_section='Math' WHERE user_id=%s", (user,))
    action = prepare(api, path, headers, "submit_application", {"application_id": app_id, "consent": True})
    api.db.execute("UPDATE candidate_profile SET bac_section='Sciences' WHERE user_id=%s", (user,))
    response = decision(api.client, path, headers, action)
    assert response.status_code == 409 and response.json()["error"]["code"] == "ACTION_STATE_CHANGED"
    assert stored(api, action)["status"] == "failed" and app_status(api, app_id) == "draft"

    action = prepare(api, path, headers, "submit_application", {"application_id": app_id, "consent": True})
    api.settings.guided_actions_enabled = False
    assert agent_security.SA76_TOOL_NAMES.isdisjoint(agent_security.enabled_tool_names())
    assert api.client.post(path + "/actions/proposals", headers=headers, json={
        "tool_name": "submit_application", "arguments": {"application_id": app_id, "consent": True},
        "expected_latest_message_id": None,
    }).status_code == 403
    response = decision(api.client, path, headers, action)
    assert response.status_code == 403
    assert stored(api, action)["status"] == "cancelled" and app_status(api, app_id) == "draft"


def test_cross_account_and_competing_slot(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    first_user, first_headers, first_path, first_app = candidate(api, status="submitted")
    second_user, second_headers, second_path, second_app = candidate(api, status="submitted")
    _, interviewer = account(api, "interviewer")
    slot_id = publish(api, interviewer)
    rejected = api.client.post(first_path + "/actions/proposals", headers=first_headers, json={
        "tool_name": "reserve_appointment", "arguments": {"application_id": second_app, "slot_id": slot_id},
        "expected_latest_message_id": None,
    })
    assert rejected.status_code in (403, 422)
    assert api.db.execute("SELECT count(*) AS n FROM agent_action_confirmation").fetchone()["n"] == 0
    first = prepare(api, first_path, first_headers, "reserve_appointment", {"application_id": first_app, "slot_id": slot_id})
    assert decision(api.client, first_path, second_headers, first, "cancel").status_code == 404
    second = prepare(api, second_path, second_headers, "reserve_appointment", {"application_id": second_app, "slot_id": slot_id})
    one, two = race(api, lambda client: decision(client, first_path, first_headers, first),
                    lambda client: decision(client, second_path, second_headers, second))
    assert sorted([one.status_code, two.status_code]) == [201, 409], (one.text, two.text)
    assert api.db.execute("SELECT count(*) AS n FROM appointment WHERE slot_id=%s", (slot_id,)).fetchone()["n"] == 1
    assert {stored(api, first)["status"], stored(api, second)["status"]} == {"executed", "failed"}


def test_status_enum_and_existing_draft_receipt(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    labels = api.db.execute(
        """SELECT e.enumlabel FROM pg_type t JOIN pg_enum e ON e.enumtypid=t.oid
           WHERE t.typname='application_status' AND t.typnamespace=current_schema()::regnamespace
           ORDER BY e.enumsortorder"""
    ).fetchall()
    assert tuple(row["enumlabel"] for row in labels) == get_args(ApplicationStatus)
    user, headers, path, existing_id = candidate(api)
    action = prepare(api, path, headers, "create_or_resume_draft", {"program_code": "IIT"})
    response = decision(api.client, path, headers, action)
    assert response.status_code == 201, response.text
    outcome = response.json()["assistant_message"]["protected_action"]["outcome"]
    assert outcome["effect"] == "existing" and outcome["resource_id"] == existing_id
    assert outcome["application_status"] == "draft"
    assert api.db.execute("SELECT count(*) AS n FROM application WHERE user_id=%s", (user,)).fetchone()["n"] == 1


def test_update_recap_resolves_destination_and_revalidates_its_selection(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    _, headers, path, app_id = candidate(api)
    campaign_id = api.db.execute(
        """INSERT INTO admission_campaign(institution_id,academic_year,opens_at,closes_at,status)
           SELECT id,'2099-2100',current_date-1,current_date+30,'open' FROM institution WHERE code='ISB'
           RETURNING id"""
    ).fetchone()["id"]
    api.db.execute("UPDATE program SET name='Formation ISB vérifiée' WHERE code='ISB'")
    arguments = {"application_id": app_id, "program_code": "ISB", "campaign_academic_year": "2099-2100"}

    proposal = prepare(api, path, headers, "update_application_draft", arguments)
    assert "Formation ISB vérifiée (ISB)" in proposal["recap"]
    assert "établissement ISB (ISB)" in proposal["recap"]
    assert "campagne : 2099-2100" in proposal["recap"]
    assert "Modifications exactes" not in proposal["recap"]
    expected = stored(api, proposal)["expected_state"]["resulting_selection"]
    assert expected["program_code"] == "ISB" and expected["campaign_id"] == campaign_id
    assert expected["campaign"]["academic_year"] == "2099-2100"
    api.db.execute("UPDATE program SET name='Formation ISB renommée' WHERE code='ISB'")
    response = decision(api.client, path, headers, proposal)
    assert response.status_code == 409 and response.json()["error"]["code"] == "ACTION_STATE_CHANGED"
    assert stored(api, proposal)["status"] == "failed"
    assert api.db.execute("SELECT program_id FROM application WHERE id=%s", (app_id,)).fetchone()["program_id"] != expected["program_id"]

    proposal = prepare(api, path, headers, "update_application_draft", arguments)
    api.db.execute("UPDATE admission_campaign SET status='closed' WHERE id=%s", (campaign_id,))
    response = decision(api.client, path, headers, proposal)
    assert response.status_code == 409 and response.json()["error"]["code"] == "ACTION_STATE_CHANGED"
    assert stored(api, proposal)["status"] == "failed"

    api.db.execute("UPDATE admission_campaign SET status='open' WHERE id=%s", (campaign_id,))
    proposal = prepare(api, path, headers, "update_application_draft", arguments)
    assert decision(api.client, path, headers, proposal).status_code == 201
    selected = api.db.execute(
        """SELECT p.code AS program_code, i.code AS institution_code, a.campaign_id
           FROM application a JOIN program p ON p.id=a.program_id
           JOIN institution i ON i.id=p.institution_id WHERE a.id=%s""", (app_id,),
    ).fetchone()
    assert selected == {"program_code": "ISB", "institution_code": "ISB", "campaign_id": campaign_id}

    # SA-74 clears the campaign when the destination institution changes without a new year.
    proposal = prepare(api, path, headers, "update_application_draft", {
        "application_id": app_id, "program_code": "IIT",
    })
    assert "formation IIT (IIT), établissement IIT (IIT), campagne : aucune campagne sélectionnée" in proposal["recap"]
    assert stored(api, proposal)["expected_state"]["resulting_selection"]["campaign_id"] is None
    assert decision(api.client, path, headers, proposal).status_code == 201
    assert api.db.execute("SELECT campaign_id FROM application WHERE id=%s", (app_id,)).fetchone()["campaign_id"] is None


def test_campaign_change_and_stale_slot_require_new_proposal(actions, monkeypatch):
    api = actions
    enabled(api, monkeypatch)
    user, headers, path, app_id = candidate(api)
    campaign_id = api.db.execute(
        """INSERT INTO admission_campaign(institution_id,academic_year,opens_at,closes_at,status)
           SELECT id,'2099-2100',current_date-1,current_date+30,'open' FROM institution WHERE code='IIT'
           RETURNING id"""
    ).fetchone()["id"]
    api.db.execute("UPDATE application SET campaign_id=%s WHERE id=%s", (campaign_id, app_id))
    proposal = prepare(api, path, headers, "submit_application", {"application_id": app_id, "consent": True})
    api.db.execute("UPDATE admission_campaign SET status='closed' WHERE id=%s", (campaign_id,))
    response = decision(api.client, path, headers, proposal)
    assert response.status_code in (409, 422) and app_status(api, app_id) == "draft"
    assert stored(api, proposal)["status"] == "failed"

    api.db.execute("UPDATE admission_campaign SET status='open' WHERE id=%s", (campaign_id,))
    proposal = prepare(api, path, headers, "submit_application", {"application_id": app_id, "consent": True})
    assert decision(api.client, path, headers, proposal).status_code == 201
    _, interviewer = account(api, "interviewer")
    slot_id = publish(api, interviewer)
    proposal = prepare(api, path, headers, "reserve_appointment", {"application_id": app_id, "slot_id": slot_id})
    other_user, other_headers, other_path, other_app = candidate(api, status="submitted")
    booked = api.client.post(f"/api/v1/candidates/me/applications/{other_app}/appointment", headers=other_headers,
                             json={"slot_id": slot_id, "confirm": True})
    assert booked.status_code == 201, booked.text
    response = decision(api.client, path, headers, proposal)
    assert response.status_code == 409 and stored(api, proposal)["status"] == "failed"
    assert app_status(api, app_id) == "submitted"
