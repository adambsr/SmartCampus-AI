"""SA-76 schema, rollout policy and bounded mocked-model guidance."""

from dataclasses import dataclass
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage
from psycopg.pq import TransactionStatus
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.schemas.agent_actions import ActorContext
from app.schemas.agent_tools import ToolExecutionResult
from app.schemas.guided_actions import CreateDraftProposal, SubmitProposal, UpdateDraftArgs
from app.schemas.interview import InterviewState
from app.services import agent_security, business_agent, catalogue_agent, guided_actions
from app.services.catalog_tools import PUBLIC_TOOL_NAMES


def test_protected_inputs_are_strict_and_consent_is_not_model_derived():
    with pytest.raises(ValidationError):
        SubmitProposal(tool_name="submit_application", arguments={"application_id": 3, "consent": "true"},
                       expected_latest_message_id=None)
    with pytest.raises(ValidationError):
        CreateDraftProposal(tool_name="create_or_resume_draft",
                            arguments={"program_code": "IIT-LIC-INFO", "actor_user_id": 4},
                            expected_latest_message_id=None)
    with pytest.raises(ValidationError):
        UpdateDraftArgs(application_id=3)


def test_rollout_flag_filters_only_sa76_tools(monkeypatch):
    off = Settings(_env_file=None, guided_actions_enabled=False)
    on = Settings(_env_file=None, guided_actions_enabled=True)
    monkeypatch.setattr(agent_security, "get_settings", lambda: off)
    assert PUBLIC_TOOL_NAMES <= agent_security.enabled_tool_names()
    assert not agent_security.SA76_TOOL_NAMES.intersection(agent_security.enabled_tool_names())
    monkeypatch.setattr(agent_security, "get_settings", lambda: on)
    assert agent_security.SA76_TOOL_NAMES <= agent_security.enabled_tool_names()


def test_exact_profile_snapshot_changes_when_a_complete_value_changes():
    row = {
        "full_name": "Candidate One", "email": "one@example.test", "current_level": "bac",
        "bac_section": "Math", "last_diploma": None, "last_diploma_specialty": None,
    }
    first = guided_actions._profile_fingerprint(row)
    row["bac_section"] = "Sciences"
    assert guided_actions._profile_fingerprint(row) != first


def test_verified_application_advances_to_the_right_form():
    listed = {"items": [{"id": 11, "status": "draft"}]}
    assert business_agent._guide("submit", [("list_my_applications", {}, listed)]).kind == "submit_application"
    owned = {"id": 12, "status": "submitted", "bookable": True}
    step = business_agent._guide("book", [("get_my_application", {"application_id": 12}, owned)])
    assert step.kind == "reserve_appointment" and step.application_id == 12


@dataclass
class _Info:
    transaction_status = TransactionStatus.IDLE


@dataclass
class _Connection:
    info = _Info()


@pytest.fixture(autouse=True)
def default_agent_policy(monkeypatch):
    monkeypatch.setattr(agent_security.agent_policy, "disabled_tool_names", lambda *_args, **_kwargs: frozenset())


def test_mocked_business_model_selects_verified_options_and_guides_form(monkeypatch):
    settings = Settings(_env_file=None, guided_actions_enabled=True, llm_context_tokens=32768,
                        account_jwt_secret=SecretStr("synthetic-local-secret-0123456789"))
    monkeypatch.setattr(agent_security, "get_settings", lambda: settings)
    actor = ActorContext("candidate", 7, uuid4(), uuid4())
    context = agent_security.TurnContext(actor, lambda *_: actor)
    calls = iter([
        AIMessage(content="", tool_calls=[{"name": "get_pre_registration_options",
                                           "args": {"program_code": "IIT-LIC-INFO"}, "id": "call-1"}]),
        AIMessage(content="Je peux vous aider à préparer le brouillon."),
    ])
    monkeypatch.setattr(catalogue_agent, "_invoke", lambda *_args, **_kwargs: next(calls))

    def dispatch(_conn, _context, name, args, call_id, allowed, seen):
        assert name in allowed and name == "get_pre_registration_options"
        return ToolExecutionResult(call_id=call_id, tool_name=name, status="ok", message="Options vérifiées.",
                                   data={"program_code": "IIT-LIC-INFO", "program_name": "Test",
                                         "institution_code": "IIT", "open_campaign_years": [],
                                         "campaign_required": True, "required_fields": ["profile.current_level"]})

    monkeypatch.setattr(agent_security, "dispatch", dispatch)
    result = business_agent.respond(_Connection(), "Je veux me préinscrire à IIT-LIC-INFO", [], settings,
                                    None, context, "pre_register")
    assert result.step is not None and result.step.kind == "create_draft"
    assert result.step.program_code == "IIT-LIC-INFO"
    assert "formulaire sécurisé" in result.text


def test_interview_read_tool_is_exposed_dispatched_and_only_reads_current_question(monkeypatch):
    settings = Settings(_env_file=None, guided_actions_enabled=True, llm_context_tokens=32768,
                        account_jwt_secret=SecretStr("synthetic-local-secret-0123456789"))
    monkeypatch.setattr(agent_security, "get_settings", lambda: settings)
    actor = ActorContext("candidate", 7, uuid4(), uuid4())
    context = agent_security.TurnContext(actor, lambda *_: actor)
    state = InterviewState(
        attempt_id=uuid4(), application_id=15, status="in_progress", answered_count=0, total_questions=6,
        current_turn_id=uuid4(), current_turn_number=1,
        current_question={"question_id": uuid4(), "version": 2, "prompt": "Current prompt", "answer_type": "free_text"},
    )
    calls = iter([AIMessage(content="", tool_calls=[{
        "name": "get_current_interview_question", "args": {"application_id": 15}, "id": "call-interview-1",
    }])])
    seen = {}

    def invoke(_settings, _deadline, _messages, definitions):
        seen["definition"] = next(item for item in definitions
                                  if item.get("function", {}).get("name") == "get_current_interview_question")
        return next(calls)

    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)

    def dispatch(_conn, received_context, name, arguments, call_id, allowed, _seen):
        assert received_context == context
        assert name == "get_current_interview_question" and name in allowed
        assert arguments == {"application_id": 15}
        assert call_id == "call-interview-1"
        return ToolExecutionResult(call_id=call_id, tool_name=name, status="ok", message="Current interview question.",
                                   data=state.model_dump(mode="json"))

    monkeypatch.setattr(agent_security, "dispatch", dispatch)
    result = business_agent.respond(_Connection(), "Quelle est ma question actuelle ?", [], settings,
                                    None, context, "interview")
    assert seen["definition"]["function"]["parameters"] == agent_security.SCOPED_TOOLS[
        "get_current_interview_question"
    ].args_model.model_json_schema()
    assert "Current prompt" in result.text and "page de l'entretien" in result.text
    assert "reference_answer" not in result.text and "criteria" not in result.text
