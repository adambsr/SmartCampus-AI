"""SA-78 access, versioned rubric and candidate projection regressions."""

from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.api.v1 import dependencies
from app.db.session import get_db
from app.main import create_app
from app.schemas.interview_question import QuestionCreate
from app.services.interview_questions import get_question_version
from tests.test_appointments import account, local_api, race  # noqa: F401

URL = "/api/v1/admin/interview-questions"
QUESTION = {
    "program_code": "IIT",
    "prompt": "Which structure follows LIFO?",
    "difficulty": "beginner",
    "answer": {
        "type": "single_choice",
        "options": [{"id": "stack", "text": "A stack"}, {"id": "queue", "text": "A queue"}],
        "correct_option_id": "stack",
    },
    "criteria": [{
        "code": "lifo",
        "competency_code": "data_structures",
        "description": "Recognizes last in, first out.",
        "max_points": 2,
    }],
}


@pytest.fixture
def bank_api(local_api):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[2]
    command.upgrade(Config(str(root / "database/alembic.ini")), "0020_interview_question_bank")
    return local_api


def test_admin_routes_require_account_and_admin_role(monkeypatch):
    app = create_app()
    monkeypatch.setitem(app.dependency_overrides, get_db, lambda: None)
    question_path = f"{URL}/{uuid4()}"
    paths = [("GET", URL), ("POST", URL), ("GET", question_path), ("POST", question_path + "/versions")]
    with TestClient(app) as client:
        for method, path in paths:
            response = client.request(method, path, json=QUESTION if method == "POST" else None)
            assert response.status_code == 401
        for role in ("candidate", "interviewer"):
            monkeypatch.setitem(app.dependency_overrides, dependencies.get_current_account, lambda: {"role": role})
            for method, path in paths:
                response = client.request(method, path, json=QUESTION if method == "POST" else None)
                assert response.status_code == 403


@pytest.mark.parametrize("invalid_answer", [
    {"type": "single_choice", "options": [{"id": "stack", "text": "A stack"}, {"id": "stack", "text": "A queue"}],
     "correct_option_id": "stack"},
    {**QUESTION["answer"], "correct_option_id": "unknown"},
    {"type": "free_text", "reference_answer": "  "},
    {"type": "free_text", "reference_answer": "Reference", "correct_option_id": "stack"},
])
def test_rejects_invalid_answer_keys(invalid_answer):
    with pytest.raises(ValidationError):
        QuestionCreate.model_validate({**QUESTION, "answer": invalid_answer})


def test_rejects_duplicate_criteria_and_non_integer_points():
    data = deepcopy(QUESTION)
    data["answer"] = {"type": "free_text", "reference_answer": "Reference"}
    data["criteria"] *= 2
    with pytest.raises(ValidationError, match="Criterion codes must be unique"):
        QuestionCreate.model_validate(data)
    data["criteria"] = [{**QUESTION["criteria"][0], "max_points": True}]
    with pytest.raises(ValidationError):
        QuestionCreate.model_validate(data)


def test_documented_admin_operations_match_runtime():
    root = Path(__file__).resolve().parents[2]
    spec = yaml.safe_load((root / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    assert {"name": "Interview question bank"} in spec["tags"]
    assert spec["security"] == [{"accountBearer": []}]
    runtime = create_app().openapi()
    for path, methods in runtime["paths"].items():
        if not path.startswith(URL):
            continue
        for method, operation in methods.items():
            documented = spec["paths"][path.removeprefix("/api/v1")][method]
            assert operation["security"] == documented["security"] == [{"accountBearer": []}]
            assert documented.get("parameters", []) == operation.get("parameters", [])
            assert documented.get("requestBody") == operation.get("requestBody")
            for status, response in documented["responses"].items():
                if status.startswith("2"):
                    assert response == operation["responses"][status]


def test_question_history_filtering_and_candidate_projection(bank_api):
    api = bank_api
    _, headers = account(api, "admin")
    assert api.client.post(URL, headers=headers, json={**QUESTION, "program_code": "MISSING"}).status_code == 404
    created = api.client.post(URL, headers=headers, json=QUESTION)
    assert created.status_code == 201, created.text
    assert created.headers["cache-control"] == "private, no-store"
    first = created.json()
    assert first["version"] == 1 and first["max_points"] == 2

    question_path = f"{URL}/{first['question_id']}"
    body = {key: value for key, value in QUESTION.items() if key != "program_code"}
    body.update(
        base_version=1,
        difficulty="advanced",
        answer={"type": "free_text", "reference_answer": "Reference text for evaluation"},
        criteria=[{**body["criteria"][0], "max_points": 4}],
    )
    revised = api.client.post(question_path + "/versions", headers=headers, json=body)
    assert revised.status_code == 201, revised.text
    second = revised.json()
    assert second["version"] == 2 and second["max_points"] == 4
    assert api.client.get(question_path, headers=headers).json() == second
    assert api.client.get(question_path, params={"version": 1}, headers=headers).json() == first
    assert api.client.get(question_path, params={"version": 3}, headers=headers).status_code == 404
    for filters, expected in [
        ({"program_code": "IIT", "difficulty": "advanced"}, [second]),
        ({"program_code": "IIT", "difficulty": "beginner"}, []),
        ({"program_code": "ISB"}, []),
    ]:
        assert api.client.get(URL, params=filters, headers=headers).json() == {"items": expected}

    question_id = UUID(first["question_id"])
    old_view = get_question_version(api.db, question_id, 1).for_candidate().model_dump()
    assert old_view == {
        "question_id": question_id, "version": 1, "prompt": QUESTION["prompt"],
        "answer_type": "single_choice", "options": QUESTION["answer"]["options"],
    }
    new_view = get_question_version(api.db, question_id, 2).for_candidate().model_dump()
    assert new_view == {**old_view, "version": 2, "answer_type": "free_text", "options": None}


def test_concurrent_revisions_cannot_replace_a_pinned_rubric(bank_api):
    api = bank_api
    _, headers = account(api, "admin")
    created = api.client.post(URL, headers=headers, json=QUESTION)
    assert created.status_code == 201, created.text
    first = created.json()
    question_path = f"{URL}/{first['question_id']}"
    body = {key: value for key, value in QUESTION.items() if key != "program_code"}

    def revise(prompt):
        return lambda client: client.post(
            question_path + "/versions", headers=headers, json={**body, "base_version": 1, "prompt": prompt},
        )

    responses = race(api, revise("Revision A"), revise("Revision B"))
    assert sorted(response.status_code for response in responses) == [201, 409]
    winner = next(response for response in responses if response.status_code == 201).json()
    loser = next(response for response in responses if response.status_code == 409).json()
    assert loser["error"]["code"] == "QUESTION_VERSION_CONFLICT"
    assert winner["version"] == 2
    assert api.client.get(question_path, headers=headers).json() == winner
    assert api.client.get(question_path, params={"version": 1}, headers=headers).json() == first
