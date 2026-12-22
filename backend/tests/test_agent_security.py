from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from psycopg.pq import TransactionStatus
from pydantic import BaseModel, ConfigDict

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.agent_actions import ActorContext
from app.schemas.agent_tools import ToolResult
from app.services import agent_security, catalog_tools, catalogue_agent


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")
    application_id: int


@pytest.mark.parametrize("role", ["visitor", "interviewer", "admin"])
def test_protected_tools_deny_roles_and_legacy_dispatch(monkeypatch, role):
    preview, execute = Mock(), Mock()
    tool = agent_security.ProtectedTool(Args, frozenset({"candidate"}), 1, preview, execute)
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", tool)
    actor = ActorContext(role, uuid4() if role == "visitor" else 2, uuid4(), uuid4())
    context = agent_security.TurnContext(actor, Mock())
    result = agent_security.dispatch(None, context, "test_submit", {"application_id": 1}, "call", {"test_submit"}, set())
    assert result.status == "denied"
    assert catalog_tools.run_tool(None, "test_submit", {"application_id": 1}).error_code == "UNKNOWN_TOOL"
    preview.assert_not_called()
    execute.assert_not_called()


def test_public_call_duplicate_with_normalized_code(monkeypatch):
    handler = Mock(return_value=ToolResult(tool="get_program", status="ok", message="Fiche"))
    monkeypatch.setitem(catalog_tools.TOOLS, "get_program", replace(catalog_tools.TOOLS["get_program"], handler=handler))
    seen = set()
    first = agent_security.dispatch(None, None, "get_program", {"program_code": "iit-test"}, "1", {"get_program"}, seen)
    second = agent_security.dispatch(None, None, "get_program", {"program_code": "IIT-TEST"}, "2", {"get_program"}, seen)
    assert first.status == "ok" and second.error_code == "DUPLICATE_TOOL_CALL"
    handler.assert_called_once()


def test_agent_rejects_existing_inference_transaction(monkeypatch):
    invoke = Mock()
    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
    conn = SimpleNamespace(info=SimpleNamespace(transaction_status=TransactionStatus.INTRANS))
    settings = Settings(_env_file=None, llm_context_tokens=32768)
    with pytest.raises(AppError, match="isolated"):
        catalogue_agent.respond(conn, "Formations", [], settings, None)
    invoke.assert_not_called()


def test_catalogue_never_exposes_protected_tool(monkeypatch):
    preview, execute = Mock(), Mock()
    monkeypatch.setitem(agent_security.SCOPED_TOOLS, "test_submit", agent_security.ProtectedTool(
        Args, frozenset({"candidate"}), 1, preview, execute,
    ))
    invoke = Mock(side_effect=[AIMessage(content="", tool_calls=[{
        "name": "test_submit", "args": {"application_id": 1, "secret": "synthetic-private"}, "id": "call"}]),
        AIMessage(content="")])
    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
    with pytest.raises(AppError) as error:
        catalogue_agent.respond(None, "Enregistre", [], Settings(_env_file=None, llm_context_tokens=32768), None,
                                allowed={*catalog_tools.PUBLIC_TOOL_NAMES, "test_submit"})
    assert error.value.code == "CATALOGUE_TOOL_DENIED"
    assert "test_submit" not in str(invoke.call_args_list[0].args[3])
    assert "synthetic-private" not in str(invoke.call_args_list[1].args[2])
    preview.assert_not_called()
    execute.assert_not_called()
