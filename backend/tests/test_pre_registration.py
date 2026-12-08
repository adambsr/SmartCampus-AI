"""SA-74 tests through the account Bearer dependency and candidate routes."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from psycopg.errors import UniqueViolation
from pydantic import SecretStr

from app.api.v1 import dependencies
from app.core.account_security import issue_access_token
from app.core.config import Settings
from app.db.session import get_db
from app.main import app
from tests.test_account_auth import Cursor, FakeConnection, _headers

APPLICATIONS = "/api/v1/candidates/me/applications"
TODAY = date(2026, 12, 8)


class DuplicateSelection(UniqueViolation):
    @property
    def diag(self):
        return SimpleNamespace(constraint_name="application_user_program_without_campaign_idx")


class RegistrationConnection(FakeConnection):
    def __init__(self):
        super().__init__()
        self.applications = {}
        self.profile_data = {}
        self.programs = {
            "IIT-LIC": dict(id=1, institution_id=1, name="Licence", institution_code="IIT", is_active=True),
            "ISB-MBA": dict(id=2, institution_id=2, name="MBA", institution_code="ISB", is_active=True),
            "IIT-OLD": dict(id=3, institution_id=1, name="Archive", institution_code="IIT", is_active=False),
        }
        self.campaigns = {}
        self.history = []
        self.changed_by = None
        self.commits = 0

    def commit(self):
        self.commits += 1
        self.changed_by = None

    def selection(self, user, program, campaign):
        return next((item for item in self.applications.values()
                     if (item["user_id"], item["program_id"], item["campaign_id"]) == (user, program, campaign)), None)

    def execute(self, sql, params=()):
        query = " ".join(sql.lower().split())
        if query.startswith("select id from app_user") and query.endswith("for update"):
            user = self.users.get(params[0])
            return Cursor(user if user and user["is_active"] and user["role"] == "candidate" else None)
        if query.startswith("select id, institution_id, is_active from program"):
            return Cursor(self.programs.get(params[0].upper()))
        if query.startswith("select id from admission_campaign"):
            return Cursor(next((row for row in self.campaigns.values()
                                if (row["institution_id"], row["academic_year"]) == params), None))
        if query.startswith("select id from application"):
            assert "campaign_id is not distinct from" in query
            return Cursor(self.selection(*params))
        if query.startswith("select set_config"):
            assert "'app.user_id'" in query and ", true)" in query
            self.changed_by = int(params[0])
            return Cursor()
        if query.startswith("insert into application "):
            user, program, campaign, source = params
            assert "on conflict do nothing" in query
            if self.selection(user, program, campaign):
                return Cursor()
            app_id = len(self.applications) + 1
            self.applications[app_id] = {
                "id": app_id, "user_id": user, "program_id": program, "campaign_id": campaign,
                "status": "draft", "source": source, "submitted_at": None, "consent_at": None,
            }
            self.history.append((app_id, None, "draft", self.changed_by))
            return Cursor({"id": app_id})
        if "from application a join app_user" in query:
            app_id, user = params
            assert "where a.id = %s and a.user_id = %s" in query
            application = self.applications.get(app_id)
            if not application or application["user_id"] != user:
                return Cursor()
            program_code, program = next((code, item) for code, item in self.programs.items()
                                         if item["id"] == application["program_id"])
            campaign = self.campaigns.get(application["campaign_id"], {})
            account = self.users[user]
            return Cursor({
                **dict.fromkeys(("current_level", "bac_section", "last_diploma", "last_diploma_specialty")),
                **self.profile_data.get(user, {}), **application, "today": TODAY,
                "full_name": account["full_name"], "email": account["email"],
                "program_code": program_code, "program_name": program["name"],
                "program_active": program["is_active"], "institution_id": program["institution_id"],
                "institution_code": program["institution_code"],
                "campaign_institution_id": campaign.get("institution_id"),
                "campaign_academic_year": campaign.get("academic_year"), "campaign_status": campaign.get("status"),
                "opens_at": campaign.get("opens_at"), "closes_at": campaign.get("closes_at"),
                "has_campaigns": any(item["institution_id"] == program["institution_id"] for item in self.campaigns.values()),
            })
        if query.startswith("select id, entry_level"):
            return Cursor({"id": 10, "entry_level": "bac", "source_url": "https://example.com/admissions"})
        if "from accepted_background" in query:
            return iter([{"kind": "bac_section", "value": "Économie"}])
        if query.startswith("update application set program_id"):
            program, campaign, app_id, user = params
            existing = self.selection(user, program, campaign)
            if existing and existing["id"] != app_id:
                raise DuplicateSelection()
            assert self.applications[app_id]["user_id"] == user
            self.applications[app_id].update(program_id=program, campaign_id=campaign)
            return Cursor()
        if query.startswith("update app_user set full_name"):
            name, user = params
            self.users[user]["full_name"] = name
            return Cursor()
        if query.startswith("insert into candidate_profile"):
            _, *fields = query.partition("(")[2].partition(")")[0].split(", ")
            user, *values = params
            self.profile_data.setdefault(user, {}).update(zip(fields, values, strict=True))
            return Cursor()
        if query.startswith("update application set status"):
            app_id, user = params
            assert "and status = 'draft'" in query
            assert self.applications[app_id]["user_id"] == user
            self.applications[app_id].update(status="submitted", submitted_at=TODAY_STAMP, consent_at=TODAY_STAMP)
            self.history.append((app_id, "draft", "submitted", self.changed_by))
            return Cursor()
        return super().execute(sql, params)


TODAY_STAMP = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


@pytest.fixture
def api(monkeypatch):
    db = RegistrationConnection()
    settings = Settings(_env_file=None, account_jwt_secret=SecretStr("sa74-test-account-secret-with-32-bytes"))
    monkeypatch.setattr(dependencies, "get_settings", lambda: settings)
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: db)
    now = datetime.now(timezone.utc)

    def auth(role="candidate", *, expired=False):
        user = db.user(f"account{db.next_user_id}@example.com", role, None)
        user["password_hash"] = "synthetic"
        sid = uuid4()
        db.sessions[sid] = {"user_id": user["id"], "revoked_at": None, "expires_at": now + timedelta(hours=1),
                            "refresh_token_hash": "synthetic"}
        token_at = now - timedelta(hours=1) if expired else now
        return user, _headers(issue_access_token(user["id"], sid, settings, token_at))

    with TestClient(app) as client:
        yield client, db, auth


def create(client, headers, program="IIT-LIC", year=None):
    return client.post(APPLICATIONS, headers=headers, json={"program_code": program, "campaign_academic_year": year})


def test_incomplete_draft_and_explicit_idempotent_submission(api):
    client, db, auth = api
    user, headers = auth()
    created = create(client, headers)
    assert created.status_code == 201
    draft = created.json()
    location = f"{APPLICATIONS}/{draft['id']}"
    assert draft["status"] == "draft" and draft["submitted_at"] is None and draft["consent_at"] is None
    assert draft["submission_issues"] == [{"field": "profile.current_level", "reason": "required"}]
    resumed = create(client, headers, "iit-lic")
    assert resumed.status_code == 200 and resumed.json() == draft
    assert client.get(location, headers=headers).json() == draft
    failed = client.post(f"{location}/submit", headers=headers, json={"consent": False})
    assert failed.status_code == 422
    assert {item["reason"] for item in failed.json()["error"]["details"]} == {"required", "consent_required"}
    assert client.get(location, headers=headers).json() == draft

    saved = client.patch(location, headers=headers, json={"profile": {"current_level": " Bac ", "bac_section": "Math"}})
    assert saved.status_code == 200
    assert saved.json()["profile"]["current_level"] == "Bac"
    assert saved.json()["eligibility_guidance"]["comparisons"] == [{"field": "profile.bac_section", "result": "not_listed"}]
    for consent in ({}, {"consent": "true"}, {"consent": 1}):
        assert client.post(f"{location}/submit", headers=headers, json=consent).status_code == 422
    sent = client.post(f"{location}/submit", headers=headers, json={"consent": True})
    assert sent.status_code == 200
    result = sent.json()
    assert result["status"] == "submitted" and result["submitted_at"] == result["consent_at"]
    assert result["submitted_at"] is not None
    assert client.post(f"{location}/submit", headers=headers, json={"consent": True}).json() == result
    assert create(client, headers).json() == result
    assert client.patch(location, headers=headers, json={"profile": {"current_level": "Master"}}).status_code == 409
    assert db.profile_data[user["id"]]["current_level"] == "Bac"
    assert db.history == [(draft["id"], None, "draft", user["id"]),
                          (draft["id"], "draft", "submitted", user["id"])]
    assert db.commits == 6


def test_scope_and_untrusted_fields(api):
    client, _, auth = api
    _, owner = auth()
    _, other = auth()
    _, expired = auth(expired=True)
    _, interviewer = auth("interviewer")
    _, admin = auth("admin")
    application = create(client, owner).json()
    location = f"{APPLICATIONS}/{application['id']}"

    for headers, status in (({}, 401), (expired, 401), (interviewer, 403), (admin, 403)):
        assert create(client, headers).status_code == status
        assert client.get(location, headers=headers).status_code == status
        assert client.patch(location, headers=headers, json={}).status_code == status
        assert client.post(f"{location}/submit", headers=headers, json={"consent": True}).status_code == status
    for method, path, payload in (
        ("get", location, {}),
        ("patch", location, {"profile": {"full_name": "Other"}}),
        ("post", f"{location}/submit", {"consent": True}),
    ):
        response = client.request(method, path, headers=other, json=payload)
        assert response.status_code == 404 and response.json()["error"]["code"] == "APPLICATION_NOT_FOUND"
    for field in ("user_id", "source", "status", "consent_at", "submitted_at"):
        assert client.post(APPLICATIONS, headers=owner, json={"program_code": "IIT-LIC", field: "fake"}).status_code == 422
    assert client.patch(location, headers=owner, json={"profile": {"email": "other@example.com"}}).status_code == 422


@pytest.mark.parametrize(("status", "opens", "closes", "expected"), [
    ("open", TODAY, TODAY, 200),
    ("open", None, None, 200),
    ("planned", None, None, 422),
    ("closed", None, None, 422),
    ("open", TODAY + timedelta(days=1), None, 422),
    ("open", None, TODAY - timedelta(days=1), 422),
])
def test_configured_campaign_requires_matching_selectable_window(api, status, opens, closes, expected):
    client, db, auth = api
    _, headers = auth()
    db.campaigns[1] = dict(id=1, institution_id=1, academic_year="2026-2027", status=status, opens_at=opens, closes_at=closes)
    assert create(client, headers, "UNKNOWN").status_code == 404
    assert create(client, headers, "IIT-OLD").status_code == 404
    assert create(client, headers, "ISB-MBA", "2026-2027").status_code == 422
    draft = create(client, headers).json()
    location = f"{APPLICATIONS}/{draft['id']}"
    client.patch(location, headers=headers, json={"profile": {"current_level": "Bac"}})
    unassigned = client.post(f"{location}/submit", headers=headers, json={"consent": True})
    assert unassigned.status_code == 422 and unassigned.json()["error"]["details"] == [
        {"field": "campaign_academic_year", "reason": "campaign_required"}
    ]
    saved = client.patch(location, headers=headers, json={"campaign_academic_year": "2026-2027"})
    assert saved.status_code == 200 and saved.json()["campaign_academic_year"] == "2026-2027"
    assert client.post(f"{location}/submit", headers=headers, json={"consent": True}).status_code == expected


def test_selection_change_and_conflict_preserves_profile(api):
    client, db, auth = api
    user, headers = auth()
    db.campaigns[1] = dict(id=1, institution_id=1, academic_year="2026-2027", status="open", opens_at=None, closes_at=None)
    first = create(client, headers, year="2026-2027").json()
    second = create(client, headers, "ISB-MBA").json()
    location = f"{APPLICATIONS}/{first['id']}"
    assert client.patch(location, headers=headers, json={"program_code": "ISB-MBA",
                                                        "profile": {"full_name": "Changed"}}).status_code == 409
    assert db.users[user["id"]]["full_name"] != "Changed"
    assert client.get(location, headers=headers).json() == first
    assert client.patch(f"{APPLICATIONS}/{second['id']}", headers=headers, json={"program_code": "IIT-LIC",
                                                                            "campaign_academic_year": "2026-2027"}).status_code == 409
    saved = client.patch(location, headers=headers, json={"campaign_academic_year": None,
                                                           "profile": {"bac_section": "ÉCONOMIE"}})
    assert saved.json()["campaign_academic_year"] is None
    assert saved.json()["eligibility_guidance"]["comparisons"][0]["result"] == "listed"
    db.programs["IIT-LIC"]["is_active"] = False
    assert {"field": "program_code", "reason": "program_unavailable"} in client.get(location, headers=headers).json()["submission_issues"]
