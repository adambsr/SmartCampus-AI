from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import create_app
from app.schemas.agent_actions import ActionDecision, ActionOutcome


@pytest.mark.parametrize("body", [{"decision": "oui"}, {"decision": True},
    {"decision": "confirm", "application_id": 1}, {"decision": "confirm", "actor_id": 1}])
def test_decision_is_explicit_and_has_no_supplied_arguments(body):
    with pytest.raises(ValidationError):
        ActionDecision.model_validate(body)


def test_outcome_rejects_private_payloads():
    with pytest.raises(ValidationError):
        ActionOutcome.model_validate({"code": "APPLICATION_SUBMITTED", "resource_kind": "application", "resource_id": 1,
                                      "email": "private@example.test"})


def test_confirmation_api_matches_documented_contract():
    with TestClient(create_app()) as client:
        generated = client.get("/openapi.json").json()
    path = "/candidates/me/conversations/{conversation_id}/actions/{confirmation_id}/decision"
    documented = yaml.safe_load((Path(__file__).resolve().parents[2] / "docs/Sprint 1/SA-5_OpenAPI.yaml").read_text(encoding="utf-8"))
    for spec, prefix in ((generated, "/api/v1"), (documented, "")):
        operation = spec["paths"][prefix + path]["post"]
        assert operation["security"] == [{"accountBearer": []}]
        assert {"201", "401", "403", "404", "409", "422", "500", "503"} <= operation["responses"].keys()
        assert spec["components"]["schemas"]["ActionDecision"]["additionalProperties"] is False
