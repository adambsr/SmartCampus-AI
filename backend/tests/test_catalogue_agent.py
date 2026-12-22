from dataclasses import replace
from unittest.mock import Mock

import pytest
from langchain_core.messages import AIMessage

from app.core.config import Settings
from app.core.errors import AppError
from app.services import agent

pytest.importorskip("app.schemas.agent_tools", reason="SA-65/66 is required for catalogue integration tests")
from app.schemas.agent_tools import ToolResult, ToolSource
from app.services import catalogue_agent


def _call(name, args, call_id="tool-1"):
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


@pytest.fixture
def settings():
    return Settings(_env_file=None, catalogue_tools_enabled=True, llm_context_tokens=32768)


@pytest.mark.parametrize(("name", "args"), [
    ("search_programs", {"institution": "IIT"}),
    ("get_program", {"program_code": "IIT-LIC-INFO"}),
    ("get_admission_requirements", {"program_code": "IIT-LIC-INFO"}),
    ("check_eligibility", {"program_code": "IIT-LIC-INFO", "background_kind": "bac_section", "value": "Math"}),
    ("recommend_programs", {"profile": {"current_level": "bac", "field_of_interest": "informatique"}}),
    ("get_tariffs", {"program_code": "IIT-LIC-INFO", "academic_year": "2026-2027"}),
])
def test_dispatch_uses_pr17_schemas_and_verified_sources(monkeypatch, settings, name, args):
    scope = args if name == "get_tariffs" else None
    handler = Mock(return_value=ToolResult(
        tool=name, status="ok", message="Résultat catalogue.",
        data={"program_code": "IIT-LIC-INFO", "tariffs": [
            {"academic_year": "2026-2027", "student_category": "national", "amount": "100.00",
             "currency": "TND", "period": "year", "is_confirmed": False},
        ]},
        sources=[
            ToolSource(label="Fiche", url="https://iit.tn/programme/"),
            ToolSource(label="Fiche répétée", url="https://iit.tn/programme/"),
            ToolSource(label="Externe", url="https://iit.tn.other.example.com/programme/"),
        ],
    ))
    registry = catalogue_agent.TOOLS
    monkeypatch.setitem(registry, name, replace(registry[name], handler=handler))
    replies = [_call(name, args)]
    if name == "search_programs":
        replies.append(AIMessage(content=""))
    replies.append(AIMessage(content="Voici une formation. https://fabricated.example.com/"))
    invoke = Mock(side_effect=replies)
    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
    result = catalogue_agent.respond(None, "Renseigne-moi.", [], settings, None, tariff_arguments=scope)
    parsed = handler.call_args.args[1]
    assert isinstance(parsed, registry[name].args_model)
    assert result.count("https://iit.tn/programme/") == 1
    assert "example.com" not in result
    if scope:
        assert "100.00 TND par an (non confirmé)" in result
        assert invoke.call_count == 1
    else:
        assert len(invoke.call_args.args) == 3
        assert invoke.call_count == len(replies)


def test_no_interest_match_asks_one_question_without_synthesis(monkeypatch, settings):
    monkeypatch.setattr(catalogue_agent.agent_security.catalog_tools, "run_validated_tool", Mock(return_value=ToolResult(
        tool="recommend_programs", status="clarification_needed", message="Précise ton projet.",
        questions=["Quel métier aimerais-tu exercer ?", "Quels domaines t'intéressent ?"],
        data={"recommendations": []},
    )))
    invoke = Mock(return_value=_call("recommend_programs", {"profile": {}}))
    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
    answer = catalogue_agent.respond(None, "Que me recommandes-tu ?", [], settings, None)
    assert answer.status == "clarification_needed"
    assert answer.answer == "Quel métier aimerais-tu exercer ?"
    invoke.assert_called_once()


@pytest.mark.parametrize(("tool", "args", "error_code"), [
    ("get_program", {}, "CATALOGUE_TOOL_FAILED"),
    ("recommend_programs", {"profile": {}}, "CATALOGUE_TOOL_DENIED"),
])
def test_invalid_or_disabled_call_never_reaches_handler(monkeypatch, settings, tool, args, error_code):
    handler = Mock(side_effect=AssertionError("handler must not run"))
    registry = catalogue_agent.TOOLS
    monkeypatch.setitem(registry, tool, replace(registry[tool], handler=handler))
    monkeypatch.setattr(catalogue_agent, "_invoke", Mock(side_effect=[_call(tool, args), AIMessage(content="")]))
    with pytest.raises(AppError) as exc:
        catalogue_agent.respond(None, "Explique-moi.", [], settings, None, allowed={"get_program"})
    assert exc.value.code == error_code
    handler.assert_not_called()


def test_more_than_three_tool_calls_fail_before_dispatch(monkeypatch, settings):
    calls = [
        {"name": "search_programs", "args": {}, "id": f"call-{index}"}
        for index in range(4)
    ]
    monkeypatch.setattr(catalogue_agent, "_invoke", Mock(return_value=AIMessage(content="", tool_calls=calls)))
    dispatch = Mock()
    monkeypatch.setattr(catalogue_agent.agent_security.catalog_tools, "run_validated_tool", dispatch)
    with pytest.raises(AppError) as exc:
        catalogue_agent.respond(None, "Compare des formations.", [], settings, None)
    assert exc.value.code == "CATALOGUE_TOOL_LIMIT"
    dispatch.assert_not_called()


def test_model_cannot_change_the_requested_tariff_year(monkeypatch, settings):
    monkeypatch.setattr(catalogue_agent, "_invoke", Mock(return_value=_call(
        "get_tariffs", {"program_code": "IIT-LIC-INFO", "academic_year": "2025-2026"},
    )))
    dispatch = Mock()
    monkeypatch.setattr(catalogue_agent.agent_security.catalog_tools, "run_validated_tool", dispatch)
    with pytest.raises(AppError) as exc:
        catalogue_agent.respond(
            None, "Tarifs du catalogue IIT-LIC-INFO en 2026-2027", [], settings, None,
            tariff_arguments={"program_code": "IIT-LIC-INFO", "academic_year": "2026-2027"},
        )
    assert exc.value.code == "CATALOGUE_TARIFF_SCOPE"
    dispatch.assert_not_called()


def test_catalogue_synthesis_unbinds_tools_after_two_rounds(monkeypatch, settings):
    invoke = Mock(side_effect=[
        _call("search_programs", {"institution": "IIT"}),
        _call("search_programs", {"institution": "ISB"}, call_id="tool-2"),
        AIMessage(content="Voici les formations trouvées."),
    ])
    monkeypatch.setattr(catalogue_agent, "_invoke", invoke)
    dispatch = Mock(return_value=ToolResult(tool="search_programs", status="ok", message="Formations trouvées."))
    monkeypatch.setattr(catalogue_agent.agent_security.catalog_tools, "run_validated_tool", dispatch)
    assert catalogue_agent.respond(None, "Compare les deux catalogues.", [], settings, None) == (
        "Voici les formations trouvées."
    )
    assert dispatch.call_count == 2
    assert bool(invoke.call_args_list[0].args[3])
    assert bool(invoke.call_args_list[1].args[3])
    assert len(invoke.call_args.args) == 3


def test_router_keeps_detailed_tariffs_on_existing_grounded_path(monkeypatch, settings):
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    monkeypatch.setattr(agent, "get_llm_tokenizer", lambda _: None)
    monkeypatch.setattr(agent, "OllamaChatModel", Mock(return_value=Mock(
        generate_json=Mock(return_value='{"action":"catalogue","text":"Tarifs"}'),
    )))
    use_catalogue = Mock()
    monkeypatch.setattr(catalogue_agent, "respond", use_catalogue)
    use_documents = Mock()
    monkeypatch.setattr(agent.grounded_answers, "answer_question", use_documents)
    question = "Quel tarif du catalogue pour IIT-LIC-INFO au barème standard ?"
    agent.respond(None, question)
    use_catalogue.assert_not_called()
    use_documents.assert_called_once()
