"""SA-79 candidate API and persistence behavior on disposable local PostgreSQL."""

import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from types import SimpleNamespace
from uuid import UUID, uuid4

import psycopg
import pytest
import yaml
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
from app.schemas.interview import InterviewAnswerRequest
from app.schemas.interview_question import QuestionCreate
from app.services import agent_security, guided_actions, interviews
from tests.test_appointments import account, application

APPLICATIONS = "/api/v1/candidates/me/applications"
ADMIN_QUESTIONS = "/api/v1/admin/interview-questions"
CHOICE = {
    "answer": {"type": "single_choice", "options": [
        {"id": "first", "text": "First option"}, {"id": "second", "text": "Second option"},
    ], "correct_option_id": "first"},
    "criteria": [{"code": "criterion", "competency_code": "competency",
                   "description": "Synthetic criterion.", "max_points": 1}],
}


def settings(**updates):
    values = {"_env_file": None, "account_jwt_secret": SecretStr("sa79-local-testing-secret-0123456789")}
    values.update(updates)
    return Settings(**values)


@pytest.fixture
def interview_api(monkeypatch):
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
    import dotenv
    import sqlalchemy
    from alembic import command
    from alembic.config import Config
    from sqlalchemy.pool import NullPool

    monkeypatch.setattr(dotenv, "load_dotenv", lambda *args, **kwargs: False)
    local_settings = settings()
    monkeypatch.setattr(dependencies, "get_settings", lambda: local_settings)
    schema = "sa79_" + uuid4().hex
    engine = sqlalchemy.create_engine("postgresql+psycopg://", poolclass=NullPool,
                                      creator=lambda: psycopg.connect(url, options=f"-csearch_path={schema},public", connect_timeout=5))
    monkeypatch.setenv("DATABASE_URL", "postgresql://offline:offline@127.0.0.1:1/offline")
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    monkeypatch.setattr(sqlalchemy, "create_engine", lambda *args, **kwargs: engine)

    def connection(*, autocommit=False):
        return psycopg.connect(url, options=f"-csearch_path={schema},public", autocommit=autocommit,
                               row_factory=dict_row, connect_timeout=5)

    app = create_app()

    def request_db():
        with connection() as db:
            yield db

    app.dependency_overrides[get_db] = request_db
    with psycopg.connect(url, autocommit=True, connect_timeout=5) as control:
        control.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        try:
            root = Path(__file__).resolve().parents[2]
            command.upgrade(Config(str(root / "database/alembic.ini")), "0021_interview_delivery")
            with connection(autocommit=True) as db, TestClient(app, raise_server_exceptions=False) as client:
                db.execute("INSERT INTO institution (code, name) VALUES ('IIT', 'IIT'), ('ISB', 'ISB')")
                db.execute("INSERT INTO program (institution_id, code, name, level) SELECT id, code, code, 'licence'::program_level FROM institution")
                yield SimpleNamespace(app=app, client=client, db=db, settings=local_settings, connect=connection)
        finally:
            engine.dispose()
            control.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))


def add_question(api, difficulty, prompt=None, program_code="IIT"):
    payload = QuestionCreate(
        program_code=program_code, prompt=prompt or f"Synthetic {difficulty} question {uuid4()}",
        difficulty=difficulty, **CHOICE,
    )
    from app.services.interview_questions import create_question
    return create_question(api.db, payload)


def seed_mix(api, beginner=2, intermediate=2, advanced=2):
    return [add_question(api, difficulty) for difficulty, count in (
        ("beginner", beginner), ("intermediate", intermediate), ("advanced", advanced),
    ) for _ in range(count)]


def candidate_application(api, status="interview_scheduled"):
    user_id, headers = account(api, "candidate")
    app_id = application(api, user_id, status=status, institution="IIT")
    return user_id, headers, app_id


def test_interview_contract_schemas_are_strict_and_candidate_safe():
    with pytest.raises(ValidationError):
        InterviewAnswerRequest.model_validate({"turn_id": str(uuid4()), "answer": {"type": "single_choice", "option_id": "first", "correct_option_id": "first"}})
    with pytest.raises(ValidationError):
        InterviewAnswerRequest.model_validate({"turn_id": str(uuid4()), "answer": {"type": "free_text", "text": "ok"}, "candidate_id": 22})
    runtime = create_app().openapi()
    path = "/api/v1/candidates/me/applications/{application_id}/interview"
    assert set(runtime["paths"][path]) >= {"get", "post"}
    assert runtime["paths"][path]["get"]["security"] == [{"accountBearer": []}]
    assert runtime["paths"][path + "/answers"]["post"]["security"] == [{"accountBearer": []}]
    with pytest.raises(ValidationError):
        settings(interview_question_count=7)


def test_interview_delivery_migration_rolls_back_and_reapplies(interview_api):
    from alembic import command
    from alembic.config import Config

    api = interview_api
    root = Path(__file__).resolve().parents[2]
    config = Config(str(root / "database/alembic.ini"))
    command.downgrade(config, "0020_interview_question_bank")
    assert api.db.execute("SELECT version_num FROM alembic_version").fetchone()["version_num"] == "0020_interview_question_bank"
    assert api.db.execute("SELECT to_regclass('interview_attempt') AS table_name").fetchone()["table_name"] is None
    command.upgrade(config, "0021_interview_delivery")
    assert api.db.execute("SELECT to_regclass('interview_attempt') AS table_name").fetchone()["table_name"] == "interview_attempt"


def test_read_adapter_uses_server_actor_and_application_scope(monkeypatch):
    from app.schemas.agent_actions import ActorContext
    from app.schemas.guided_actions import ApplicationArgs

    expected = interviews.InterviewState(
        attempt_id=uuid4(), application_id=15, status="in_progress", answered_count=0, total_questions=6,
        current_turn_id=uuid4(), current_turn_number=1,
        current_question={"question_id": uuid4(), "version": 1, "prompt": "Safe prompt", "answer_type": "free_text"},
    )
    observed = {}

    def current(_conn, *, actor, application_id):
        observed.update(actor=actor, application_id=application_id)
        return expected

    monkeypatch.setattr(interviews, "get_current", current)
    actor = ActorContext("candidate", 73, uuid4(), uuid4())
    adapter = guided_actions.BUSINESS_TOOLS["get_current_interview_question"]
    result = adapter.handler(None, actor, ApplicationArgs(application_id=15))
    assert observed == {"actor": {"id": 73, "role": "candidate"}, "application_id": 15}
    assert result == expected and "correct_option_id" not in result.model_dump_json()


def test_interview_documented_contract_matches_runtime():
    root = Path(__file__).resolve().parents[2]
    spec = yaml.safe_load((root / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    runtime = create_app().openapi()
    for path, methods in runtime["paths"].items():
        if not path.startswith(APPLICATIONS) or "/interview" not in path:
            continue
        for method, operation in methods.items():
            documented = spec["paths"][path.removeprefix("/api/v1")][method]
            assert operation["security"] == documented["security"] == [{"accountBearer": []}]
            assert documented.get("parameters", []) == operation.get("parameters", [])
            assert documented.get("requestBody") == operation.get("requestBody")
            for code, response in documented["responses"].items():
                if code.startswith("2"):
                    assert response == operation["responses"][code]


def test_candidate_ownership_and_interview_scheduled_eligibility(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, owner, app_id = candidate_application(api)
    _, other, _ = candidate_application(api)
    _, submitted_headers, submitted_id = candidate_application(api, status="submitted")
    assert api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=other).status_code == 404
    ineligible = api.client.post(f"{APPLICATIONS}/{submitted_id}/interview", headers=submitted_headers)
    assert ineligible.status_code == 409, ineligible.text
    assert ineligible.json()["error"]["code"] == "APPLICATION_NOT_ELIGIBLE"
    assert api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=owner).status_code == 201


def test_non_candidate_role_is_denied_before_interview_service(monkeypatch):
    app = create_app()
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    monkeypatch.setitem(app.dependency_overrides, dependencies.get_current_account,
                        lambda: {"id": 42, "role": "interviewer"})
    with TestClient(app) as client:
        response = client.get(f"{APPLICATIONS}/15/interview")
    assert response.status_code == 403


def test_start_pins_exact_versions_safe_projection_and_resumes(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    versions = seed_mix(api)
    _, headers, app_id = candidate_application(api)
    path = f"{APPLICATIONS}/{app_id}/interview"
    first = api.client.post(path, headers=headers)
    assert first.status_code == 201, first.text
    state = first.json()
    assert state["answered_count"] == 0 and state["total_questions"] == 6
    assert set(state["current_question"]) == {"question_id", "version", "prompt", "answer_type", "options"}
    assert "correct_option_id" not in first.text and "criteria" not in first.text
    stored = api.db.execute(
        "SELECT question_id, question_version, sequence_number FROM interview_turn WHERE attempt_id = %s ORDER BY sequence_number",
        (state["attempt_id"],),
    ).fetchall()
    assert len(stored) == 6 and len({row["question_id"] for row in stored}) == 6
    assert {(row["question_id"], row["question_version"]) for row in stored} <= {
        (question.question_id, question.version) for question in versions
    }
    repeat = api.client.post(path, headers=headers)
    assert repeat.status_code == 200 and repeat.json() == state
    current = api.client.get(path, headers=headers)
    assert current.json() == state
    question_id = UUID(state["current_question"]["question_id"])
    # SA-78 revisions append. Add a newer version directly to prove the pinned turn remains on v1.
    api.db.execute(
        """INSERT INTO interview_question_version (question_id, version, prompt, difficulty, answer, criteria)
           SELECT question_id, 2, 'A later revision', difficulty, answer, criteria
           FROM interview_question_version WHERE question_id = %s AND version = 1""", (question_id,),
    )
    assert api.client.get(path, headers=headers).json()["current_question"]["version"] == 1


def test_pagination_uses_questions_after_first_fifty(interview_api, monkeypatch):
    api = interview_api
    policy = settings(interview_question_count=55, interview_beginner_question_count=51,
                      interview_intermediate_question_count=2, interview_advanced_question_count=2)
    monkeypatch.setattr(interviews, "get_settings", lambda: policy)
    bank = seed_mix(api, beginner=51, intermediate=2, advanced=2)
    _, headers, app_id = candidate_application(api)
    response = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers)
    assert response.status_code == 201, response.text
    turns = api.db.execute("SELECT question_id FROM interview_turn WHERE attempt_id = %s", (response.json()["attempt_id"],)).fetchall()
    assert {row["question_id"] for row in turns} == {question.question_id for question in bank}


def test_insufficient_bank_fails_without_partial_attempt(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api, beginner=2, intermediate=1, advanced=2)
    _, headers, app_id = candidate_application(api)
    response = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "QUESTION_BANK_INSUFFICIENT"
    assert api.db.execute("SELECT count(*) FROM interview_attempt WHERE application_id = %s", (app_id,)).fetchone()["count"] == 0


def test_answer_validation_idempotency_and_stale_turn(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, headers, app_id = candidate_application(api)
    path = f"{APPLICATIONS}/{app_id}/interview"
    state = api.client.post(path, headers=headers).json()
    turn_id = state["current_turn_id"]
    invalid = api.client.post(path + "/answers", headers=headers,
                              json={"turn_id": turn_id, "answer": {"type": "single_choice", "option_id": "missing"}})
    assert invalid.status_code == 422
    answer = {"turn_id": turn_id, "answer": {"type": "single_choice", "option_id": "first"}}
    submitted = api.client.post(path + "/answers", headers=headers, json=answer)
    assert submitted.status_code == 200 and submitted.json()["answered_count"] == 1, submitted.text
    retry = api.client.post(path + "/answers", headers=headers, json=answer)
    assert retry.status_code == 200 and retry.json() == submitted.json()
    conflict = api.client.post(path + "/answers", headers=headers,
                               json={"turn_id": turn_id, "answer": {"type": "single_choice", "option_id": "second"}})
    assert conflict.status_code == 409
    future_turn = api.db.execute(
        "SELECT id FROM interview_turn WHERE attempt_id = %s AND sequence_number = 3", (state["attempt_id"],),
    ).fetchone()["id"]
    stale = api.client.post(path + "/answers", headers=headers,
                            json={"turn_id": str(future_turn), "answer": {"type": "single_choice", "option_id": "first"}})
    assert stale.status_code == 409


def test_free_text_answer_is_recorded_for_the_pinned_version(interview_api, monkeypatch):
    api = interview_api
    policy = settings(interview_question_count=1, interview_beginner_question_count=1,
                      interview_intermediate_question_count=0, interview_advanced_question_count=0)
    monkeypatch.setattr(interviews, "get_settings", lambda: policy)
    from app.services.interview_questions import create_question
    question = create_question(api.db, QuestionCreate(
        program_code="IIT", prompt="Explain a synthetic concept.", difficulty="beginner",
        answer={"type": "free_text", "reference_answer": "Private reference answer."},
        criteria=[{"code": "explanation", "competency_code": "reasoning",
                   "description": "Private grading criterion.", "max_points": 1}],
    ))
    _, headers, app_id = candidate_application(api)
    path = f"{APPLICATIONS}/{app_id}/interview"
    state = api.client.post(path, headers=headers).json()
    assert state["current_question"]["question_id"] == str(question.question_id)
    assert "Private reference" not in api.client.get(path, headers=headers).text
    response = api.client.post(path + "/answers", headers=headers, json={
        "turn_id": state["current_turn_id"], "answer": {"type": "free_text", "text": "My answer."},
    })
    assert response.status_code == 200 and response.json()["status"] == "completed"
    saved = api.db.execute("SELECT answer FROM interview_turn WHERE attempt_id = %s", (state["attempt_id"],)).fetchone()
    assert saved["answer"] == {"type": "free_text", "text": "My answer."}


def test_turn_foreign_key_rejects_missing_question_version(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, headers, app_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers).json()
    unrelated_question = add_question(api, "beginner", program_code="ISB")
    from psycopg.errors import ForeignKeyViolation
    with pytest.raises(ForeignKeyViolation):
        api.db.execute(
            "INSERT INTO interview_turn (id, attempt_id, sequence_number, question_id, question_version) VALUES (%s, %s, 99, %s, 999)",
            (uuid4(), state["attempt_id"], unrelated_question.question_id),
        )
    api.db.rollback()


def test_composite_foreign_key_rejects_version_from_another_question(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    bank = seed_mix(api)
    _, headers, app_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers).json()
    first = add_question(api, "beginner", program_code="ISB")
    second = add_question(api, "beginner", program_code="ISB")
    # Version 2 exists, but only for the second question.
    api.db.execute(
        """INSERT INTO interview_question_version (question_id, version, prompt, difficulty, answer, criteria)
           SELECT question_id, 2, 'Synthetic second revision', difficulty, answer, criteria
           FROM interview_question_version WHERE question_id = %s AND version = 1""",
        (second.question_id,),
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        api.db.execute(
            """INSERT INTO interview_turn
               (id, attempt_id, sequence_number, question_id, question_version)
               VALUES (%s, %s, 99, %s, %s)""",
            (uuid4(), state["attempt_id"], first.question_id, 2),
        )
    api.db.rollback()


def test_concurrent_start_creates_one_attempt(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, headers, app_id = candidate_application(api)
    barrier = Barrier(2)

    def call(_client):
        barrier.wait(timeout=10)
        return _client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers)

    def request():
        with TestClient(api.app, raise_server_exceptions=False) as client:
            return call(client)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: request(), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 201]
    assert responses[0].json()["attempt_id"] == responses[1].json()["attempt_id"]
    assert api.db.execute("SELECT count(*) FROM interview_attempt WHERE application_id = %s", (app_id,)).fetchone()["count"] == 1


def test_concurrent_identical_answer_submissions_are_idempotent(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, headers, app_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers).json()
    path = f"{APPLICATIONS}/{app_id}/interview/answers"
    payload = {"turn_id": state["current_turn_id"], "answer": {"type": "single_choice", "option_id": "first"}}
    barrier = Barrier(2)

    def request():
        with TestClient(api.app, raise_server_exceptions=False) as client:
            barrier.wait(timeout=10)
            return client.post(path, headers=headers, json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(lambda _: request(), range(2)))
    assert [response.status_code for response in responses] == [200, 200]
    assert responses[0].json() == responses[1].json()
    assert api.db.execute(
        "SELECT count(*) FROM interview_turn WHERE attempt_id = %s AND answered_at IS NOT NULL",
        (state["attempt_id"],),
    ).fetchone()["count"] == 1


def test_concurrent_conflicting_answer_submissions_preserve_one_answer(interview_api, monkeypatch):
    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    _, headers, app_id = candidate_application(api)
    state = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers).json()
    path = f"{APPLICATIONS}/{app_id}/interview/answers"
    payloads = [
        {"turn_id": state["current_turn_id"], "answer": {"type": "single_choice", "option_id": option}}
        for option in ("first", "second")
    ]
    barrier = Barrier(2)

    def request(payload):
        with TestClient(api.app, raise_server_exceptions=False) as client:
            barrier.wait(timeout=10)
            return client.post(path, headers=headers, json=payload)

    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(executor.map(request, payloads))
    assert sorted(response.status_code for response in responses) == [200, 409]
    stored = api.db.execute(
        "SELECT answer FROM interview_turn WHERE id = %s", (state["current_turn_id"],),
    ).fetchone()["answer"]
    assert stored in (payload["answer"] for payload in payloads)


def test_read_only_agent_adapter_uses_policy_hook_and_safe_model(monkeypatch):
    tool = agent_security.SCOPED_TOOLS["get_current_interview_question"]
    assert tool.roles == frozenset({"candidate"})
    assert tool.args_model.model_config.get("extra") == "forbid"
    assert "current_question" in tool.result_model.model_fields
    assert "correct_option_id" not in tool.result_model.model_fields
    disabled = settings(guided_actions_enabled=True)
    monkeypatch.setattr(agent_security, "get_settings", lambda: disabled)
    monkeypatch.setattr(agent_security, "enabled_tool_names", lambda: frozenset())
    actor = {"role": "candidate", "id": 7}
    result = agent_security.dispatch(None, None, "get_current_interview_question", {"application_id": 1},
                                     "call-interview", {"get_current_interview_question"}, set())
    assert result.call_id == "call-interview" and result.status == "denied"


def test_read_only_agent_adapter_dispatches_owned_candidate_question(interview_api, monkeypatch):
    from app.schemas.agent_actions import ActorContext

    api = interview_api
    monkeypatch.setattr(interviews, "get_settings", lambda: settings())
    seed_mix(api)
    candidate_id, headers, app_id = candidate_application(api)
    other_id, other_headers, other_app_id = candidate_application(api)
    interview = api.client.post(f"{APPLICATIONS}/{app_id}/interview", headers=headers)
    assert interview.status_code == 201
    other_interview = api.client.post(f"{APPLICATIONS}/{other_app_id}/interview", headers=other_headers)
    assert other_interview.status_code == 201

    conversation_id = uuid4()
    visitor_id = uuid4()
    api.db.execute(
        """INSERT INTO visitor_session
           (id, created_at, last_activity_at, idle_expires_at, absolute_expires_at, refresh_token_hash)
           VALUES (%s, now(), now(), now() + interval '30 minutes', now() + interval '1 day', %s)""",
        (visitor_id, uuid4().hex),
    )
    api.db.execute(
        "INSERT INTO conversation (id, visitor_session_id, user_id, channel, created_at) VALUES (%s, %s, %s, 'text', now())",
        (conversation_id, visitor_id, candidate_id),
    )
    actor = ActorContext("candidate", candidate_id, uuid4(), conversation_id)
    context = agent_security.TurnContext(actor, lambda _conn, _lock: actor)
    tool_name = "get_current_interview_question"
    monkeypatch.setattr(agent_security, "get_settings", lambda: settings(guided_actions_enabled=True))
    monkeypatch.setattr(agent_security, "enabled_tool_names", lambda: frozenset({tool_name}))

    result = agent_security.dispatch(api.db, context, tool_name, {"application_id": app_id},
                                     "model-call-79-positive", {tool_name}, set())
    assert isinstance(result, agent_security.ToolExecutionResult)
    assert result.status == "ok" and result.call_id == "model-call-79-positive"
    assert result.data["application_id"] == app_id
    assert result.data["current_question"] == interview.json()["current_question"]
    assert "reference_answer" not in result.model_dump_json()
    assert "correct_option_id" not in result.model_dump_json()
    assert "criteria" not in result.model_dump_json()

    # Identity is absent from the strict tool schema and cannot be supplied by the model.
    injected = agent_security.dispatch(api.db, context, tool_name,
                                       {"application_id": app_id, "candidate_id": other_id},
                                       "model-call-79-injected", {tool_name}, set())
    assert injected.status == "error" and injected.error_code == "INVALID_ARGUMENTS"

    # A valid application argument for another candidate still fails in the ownership-scoped service.
    denied = agent_security.dispatch(api.db, context, tool_name, {"application_id": other_app_id},
                                     "model-call-79-other", {tool_name}, set())
    assert denied.status == "denied" and denied.call_id == "model-call-79-other"
