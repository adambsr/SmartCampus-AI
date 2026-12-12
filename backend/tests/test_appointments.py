"""SA-75 contract and opt-in endpoint tests on disposable local PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row
from pydantic import SecretStr, ValidationError

from app.api.v1 import dependencies
from app.core.account_security import issue_access_token
from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.schemas.appointment import AppointmentConfirm, SlotCreate

STAFF_SLOTS = "/api/v1/interviewers/me/appointment-slots"
APPLICATIONS = "/api/v1/candidates/me/applications"
CANDIDATE_APPOINTMENTS = "/api/v1/candidates/me/appointments"


@pytest.mark.parametrize("bad_time", ["2026-12-08", "2026-12-08T12:00Z", "2026-12-08T12:00+01:00", 0])
def test_slot_request_requires_a_local_datetime(bad_time):
    with pytest.raises(ValidationError):
        SlotCreate(institution_code="IIT", starts_at_local=bad_time, ends_at_local="2026-12-08T13:00")


def test_booking_contract_uses_authenticated_routes_and_strict_confirmation():
    with pytest.raises(ValidationError):
        AppointmentConfirm(slot_id=1, confirm="true")
    with pytest.raises(ValidationError):
        AppointmentConfirm(slot_id=1, confirm=True, user_id=2)
    with TestClient(create_app()) as client:
        contract = client.get("/openapi.json").json()["paths"]
    for path, methods in (
        (STAFF_SLOTS, ("get", "post")),
        (APPLICATIONS + "/{application_id}/appointment-slots", ("get",)),
        (APPLICATIONS + "/{application_id}/appointment", ("post",)),
        (CANDIDATE_APPOINTMENTS, ("get",)),
    ):
        for method in methods:
            assert contract[path][method]["security"] == [{"accountBearer": []}]
    assert {"200", "201", "409"} <= set(contract[APPLICATIONS + "/{application_id}/appointment"]["post"]["responses"])


@pytest.fixture
def local_api(monkeypatch):
    if os.environ.get("SMARTCAMPUS_RUN_LOCAL_MIGRATION_TESTS") != "1":
        pytest.skip("Disposable local PostgreSQL verification requires opt-in.")
    url = os.environ.get("SMARTCAMPUS_LOCAL_MIGRATION_URL", "")
    target = conninfo_to_dict(url)
    if (target.get("host") not in ("127.0.0.1", "::1") or not target.get("port") or not target.get("dbname")
            or {"hostaddr", "service", "options"} & target.keys()):
        pytest.fail("Provide an explicit disposable PostgreSQL loopback URL.")
    for key in os.environ:
        if key.startswith("PG"):
            monkeypatch.delenv(key)
    alembic = pytest.importorskip("alembic.command")
    from alembic.config import Config
    import dotenv
    import sqlalchemy
    from sqlalchemy.pool import NullPool

    schema = "sa75_" + uuid4().hex
    options = f"-csearch_path={schema},public -cstatement_timeout=10000"
    settings = Settings(_env_file=None, account_jwt_secret=SecretStr("sa75-local-testing-secret-0123456789"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@127.0.0.1:1/offline")
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    monkeypatch.setattr(dependencies, "get_settings", lambda: settings)
    engine = sqlalchemy.create_engine("postgresql+psycopg://", poolclass=NullPool,
                                      creator=lambda: psycopg.connect(url, options=options, connect_timeout=5))
    monkeypatch.setattr(sqlalchemy, "create_engine", lambda *args, **kwargs: engine)

    def connection(*, autocommit=False):
        return psycopg.connect(url, options=options, autocommit=autocommit, row_factory=dict_row,
                               connect_timeout=5)

    app = create_app()

    def request_db():
        with connection() as db:
            yield db

    app.dependency_overrides[get_db] = request_db
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as control:
        control.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            root = Path(__file__).resolve().parents[2]
            alembic.upgrade(Config(str(root / "database/alembic.ini")), "0010_appointment_booking")
            with connection(autocommit=True) as db, TestClient(app, raise_server_exceptions=False) as client:
                db.execute("INSERT INTO institution (code, name) VALUES ('IIT', 'IIT'), ('ISB', 'ISB')")
                db.execute("""INSERT INTO program (institution_id, code, name, level)
                              SELECT id, code, name, 'licence'::program_level FROM institution""")
                yield SimpleNamespace(app=app, client=client, db=db, settings=settings, connect=connection)
        finally:
            engine.dispose()
            control.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def account(api, role):
    user = api.db.execute(
        """INSERT INTO app_user (email, full_name, role, password_hash)
           VALUES (%s, %s, %s, 'synthetic') RETURNING id""",
        (f"{uuid4().hex}@example.com", role.capitalize(), role),
    ).fetchone()["id"]
    if role == "candidate":
        api.db.execute("INSERT INTO candidate_profile (user_id) VALUES (%s)", (user,))
    session_id = uuid4()
    api.db.execute(
        """INSERT INTO account_session (id, user_id, refresh_token_hash, expires_at)
           VALUES (%s, %s, %s, now() + interval '1 hour')""",
        (session_id, user, uuid4().hex),
    )
    token = issue_access_token(user, session_id, api.settings, datetime.now(timezone.utc))
    return user, {"Authorization": f"Bearer {token}"}


def application(api, user, status="submitted", institution="IIT"):
    return api.db.execute(
        """INSERT INTO application (user_id, program_id, status, consent_at, submitted_at)
           SELECT %s, id, %s::application_status, CASE WHEN %s <> 'draft' THEN now() END,
                  CASE WHEN %s <> 'draft' THEN now() END FROM program WHERE code = %s RETURNING id""",
        (user, status, status, status, institution),
    ).fetchone()["id"]


def slot_input(start="09:00", end="10:00", institution="IIT"):
    day = (datetime.now(timezone.utc) + timedelta(days=3)).date()
    return {"institution_code": institution, "starts_at_local": f"{day}T{start}", "ends_at_local": f"{day}T{end}"}


def publish(api, headers, **kwargs):
    response = api.client.post(STAFF_SLOTS, headers=headers, json=slot_input(**kwargs))
    assert response.status_code == 201, response.json()
    return response.json()["id"]


def booking(client, headers, app_id, slot_id, *, confirm=True):
    return client.post(f"{APPLICATIONS}/{app_id}/appointment", headers=headers,
                       json={"slot_id": slot_id, "confirm": confirm})


def race(api, first, second):
    barrier = Barrier(2, timeout=10)

    def run(call):
        with TestClient(api.app, raise_server_exceptions=False) as client:
            barrier.wait()
            return call(client)

    with ThreadPoolExecutor(max_workers=2) as executor:
        return list(executor.map(run, (first, second)))


def test_create_availability_and_confirm_with_exact_ownership(local_api):
    api = local_api
    staff_id, staff = account(api, "interviewer")
    _, other_staff = account(api, "interviewer")
    _, admin = account(api, "admin")
    user, candidate = account(api, "candidate")
    outsider_id, outsider = account(api, "candidate")
    app_id = application(api, user)
    other_app = application(api, outsider_id)
    legacy, _ = account(api, "candidate")
    application(api, legacy, "interview_scheduled")
    slot_id = publish(api, staff)
    foreign_slot = publish(api, staff, start="11:00", end="12:00", institution="ISB")

    expected = api.db.execute(
        "SELECT %s::timestamp AT TIME ZONE 'Africa/Tunis' AS starts_at", (slot_input()["starts_at_local"],),
    ).fetchone()["starts_at"]
    repeat = api.client.post(STAFF_SLOTS, headers=staff, json=slot_input())
    assert repeat.status_code == 200 and repeat.json()["id"] == slot_id
    assert datetime.fromisoformat(repeat.json()["starts_at"]) == expected
    assert api.client.post(STAFF_SLOTS, headers=staff, json=slot_input(start="10:00", end="11:00")).status_code == 201
    assert api.client.post(STAFF_SLOTS, headers=staff,
                           json=slot_input(start="09:30", end="10:30", institution="ISB")).status_code == 409
    assert api.client.post(STAFF_SLOTS, headers=staff, json=slot_input(end="08:00")).status_code == 422
    past = {**slot_input(), "starts_at_local": "2000-01-01T10:00", "ends_at_local": "2000-01-01T11:00"}
    assert api.client.post(STAFF_SLOTS, headers=staff, json=past).status_code == 422
    assert api.client.post(STAFF_SLOTS, headers=staff, json=slot_input(institution="UNKNOWN")).status_code == 404
    for wrong_role in (admin, candidate):
        assert api.client.get(STAFF_SLOTS, headers=wrong_role).status_code == 403
        assert api.client.post(STAFF_SLOTS, headers=wrong_role, json=slot_input()).status_code == 403
    for wrong_role in (admin, staff):
        assert api.client.get(CANDIDATE_APPOINTMENTS, headers=wrong_role).status_code == 403
        assert booking(api.client, wrong_role, app_id, slot_id).status_code == 403
    assert api.client.get(STAFF_SLOTS).status_code == 401

    available = f"{APPLICATIONS}/{app_id}/appointment-slots"
    slots = api.client.get(available, headers=candidate).json()["items"]
    assert slots[0]["id"] == slot_id
    assert {slot["institution_code"] for slot in slots} == {"IIT"}
    assert all(set(slot) == {"id", "institution_code", "starts_at", "ends_at"} for slot in slots)
    assert api.client.get(available, headers=outsider).status_code == 404
    assert booking(api.client, outsider, app_id, slot_id).status_code == 404
    assert booking(api.client, candidate, app_id, foreign_slot).status_code == 404
    assert booking(api.client, candidate, app_id, slot_id, confirm=False).status_code == 422

    confirmed = booking(api.client, candidate, app_id, slot_id)
    assert confirmed.status_code == 201, confirmed.json()
    assert booking(api.client, candidate, app_id, slots[1]["id"]).status_code == 409
    assert booking(api.client, outsider, other_app, slot_id).status_code == 409
    assert all(slot["id"] != slot_id for slot in
               api.client.get(f"{APPLICATIONS}/{other_app}/appointment-slots", headers=outsider).json()["items"])
    assert api.client.get(CANDIDATE_APPOINTMENTS, headers=candidate).json()["items"] == [confirmed.json()]
    assert api.client.get(CANDIDATE_APPOINTMENTS, headers=outsider).json() == {"items": []}
    staff_slot = api.client.get(STAFF_SLOTS, headers=staff).json()["items"][0]
    assert staff_slot["appointment"]["candidate_id"] == user
    assert api.client.get(STAFF_SLOTS, headers=other_staff).json() == {"items": []}
    assert api.client.get(f"/api/v1/candidates/{user}", headers=staff).status_code == 200
    assert api.client.get(f"/api/v1/candidates/{user}", headers=other_staff).status_code == 404
    assert api.client.get(f"/api/v1/candidates/{user}", headers=admin).status_code == 200
    assert api.client.get(f"/api/v1/candidates/{legacy}", headers=other_staff).status_code == 200
    assert api.db.execute("SELECT interviewer_id FROM appointment_slot WHERE id = %s",
                          (slot_id,)).fetchone()["interviewer_id"] == staff_id


def test_invalid_states_and_inactive_interviewer(local_api):
    api = local_api
    interviewer, staff = account(api, "interviewer")
    slot_id = publish(api, staff)
    for state in ("draft", "qcm_pending", "interview_scheduled", "accepted", "waitlisted", "rejected", "enrolled", "abandoned"):
        user, headers = account(api, "candidate")
        app_id = application(api, user, state)
        assert api.client.get(f"{APPLICATIONS}/{app_id}/appointment-slots", headers=headers).status_code == 409
        assert booking(api.client, headers, app_id, slot_id).status_code == 409
    user, headers = account(api, "candidate")
    app_id = application(api, user)
    api.db.execute("UPDATE app_user SET is_active = false WHERE id = %s", (interviewer,))
    assert api.client.get(f"{APPLICATIONS}/{app_id}/appointment-slots", headers=headers).json() == {"items": []}
    assert booking(api.client, headers, app_id, slot_id).status_code == 409


def test_concurrent_publication_and_slot_booking(local_api):
    api = local_api
    _, staff = account(api, "interviewer")
    published = race(api,
                     lambda http: http.post(STAFF_SLOTS, headers=staff, json=slot_input()),
                     lambda http: http.post(STAFF_SLOTS, headers=staff, json=slot_input(institution="ISB")))
    assert sorted(response.status_code for response in published) == [201, 409]
    slot = next(response.json() for response in published if response.status_code == 201)
    selected = []
    for _ in range(2):
        user, headers = account(api, "candidate")
        app_id = application(api, user, institution=slot["institution_code"])
        selected.append((user, headers, app_id))
    first, second = selected
    responses = race(api, lambda http: booking(http, first[1], first[2], slot["id"]),
                     lambda http: booking(http, second[1], second[2], slot["id"]))
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response.json() for response in responses if response.status_code == 201)
    user, headers, app_id = next(selection for selection in selected if selection[2] == winner["application_id"])
    retry = booking(api.client, headers, app_id, slot["id"])
    assert retry.status_code == 200 and retry.json() == winner
    assert api.db.execute(
        """SELECT from_status::text, to_status::text, changed_by FROM application_history
           WHERE application_id = %s ORDER BY id DESC LIMIT 1""", (app_id,),
    ).fetchone() == {"from_status": "submitted", "to_status": "interview_scheduled", "changed_by": user}
    assert api.db.execute("SELECT count(*) FROM appointment").fetchone()["count"] == 1
    assert api.db.execute("SELECT count(*) FROM application_history WHERE to_status = 'interview_scheduled'").fetchone()["count"] == 1


def test_concurrent_candidate_bookings_overlap_and_failed_update_rolls_back(local_api):
    api = local_api
    _, first_staff = account(api, "interviewer")
    _, second_staff = account(api, "interviewer")
    first_slot = publish(api, first_staff)
    second_slot = publish(api, second_staff, institution="ISB")
    user, headers = account(api, "candidate")
    first_app = application(api, user)
    second_app = application(api, user, institution="ISB")
    results = race(api, lambda http: booking(http, headers, first_app, first_slot),
                   lambda http: booking(http, headers, second_app, second_slot))
    assert sorted(item.status_code for item in results) == [201, 409]
    assert next(item.json()["error"]["code"] for item in results if item.status_code == 409) == "APPOINTMENT_OVERLAP"

    slot = publish(api, first_staff, start="14:00", end="15:00")
    other, other_headers = account(api, "candidate")
    other_app = application(api, other)
    api.db.execute("""
        CREATE FUNCTION sa75_fail_scheduling() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION 'Synthetic scheduling failure'; END;
        $$;
        CREATE TRIGGER zz_sa75_fail_scheduling AFTER UPDATE OF status ON application
        FOR EACH ROW WHEN (NEW.status = 'interview_scheduled') EXECUTE FUNCTION sa75_fail_scheduling();
        """)
    failed = booking(api.client, other_headers, other_app, slot)
    assert failed.status_code == 500
    assert api.db.execute("SELECT status::text FROM application WHERE id = %s", (other_app,)).fetchone()["status"] == "submitted"
    assert api.db.execute("SELECT 1 FROM appointment WHERE slot_id = %s", (slot,)).fetchone() is None
    assert api.db.execute("SELECT count(*) FROM application_history WHERE application_id = %s",
                          (other_app,)).fetchone()["count"] == 1
