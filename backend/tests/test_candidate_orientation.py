from app.api.v1.endpoints import candidates
from app.core.config import Settings
from app.services import agent_policy
from tests.test_admin_documents import api  # noqa: F401


def test_orientation_clarifies_without_guessing_and_respects_policy(api, monkeypatch):
    client, auth, _ = api
    _, headers = auth('candidate')
    monkeypatch.setattr(candidates, 'get_settings', lambda: Settings(_env_file=None, catalogue_tools_enabled=True))
    monkeypatch.setattr(agent_policy, 'disabled_tool_names', lambda db: frozenset())
    response = client.post('/api/v1/candidates/me/orientation', headers=headers, json={'profile': {}})
    assert response.status_code == 200
    assert response.json()['status'] == 'clarification_needed'
    assert response.json()['questions']
    monkeypatch.setattr(agent_policy, 'disabled_tool_names', lambda db: {'recommend_programs'})
    assert client.post('/api/v1/candidates/me/orientation', headers=headers, json={'profile': {}}).status_code == 403


def test_orientation_requires_candidate_and_strict_fields(api):
    client, auth, _ = api
    for role in ('admin', 'interviewer'):
        _, headers = auth(role)
        assert client.post('/api/v1/candidates/me/orientation', headers=headers, json={'profile': {}}).status_code == 403
    _, headers = auth('candidate')
    assert client.post('/api/v1/candidates/me/orientation', headers=headers, json={'profile': {'user_id': 123}}).status_code == 422
