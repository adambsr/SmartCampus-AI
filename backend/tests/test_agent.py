import json
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import agent, grounded_answers


@pytest.fixture
def router(monkeypatch):
    settings = Settings(_env_file=None)
    model = Mock()
    search = Mock()
    monkeypatch.setattr(agent, "get_settings", lambda: settings)
    monkeypatch.setattr(agent, "get_llm_tokenizer", lambda _: None)
    monkeypatch.setattr(agent, "get_system_prompt", lambda: "SmartCampus routing")
    monkeypatch.setattr(agent, "OllamaChatModel", lambda _: model)
    monkeypatch.setattr(grounded_answers, "answer_question", search)
    return model.generate_json, search


def test_recall_uses_supplied_history_without_retrieval(router):
    generate, search = router
    history = [{"role": "user", "content": "J'aime les maths."}]
    generate.return_value = json.dumps({"action": "reply", "text": "Tu aimes les maths."})
    assert agent.respond(None, "Tu te rappelles ?", history=history) == "Tu aimes les maths."
    assert generate.call_args.args[0][0]["content"] == "SmartCampus routing"
    assert generate.call_args.args[0][1] == history[0]
    search.assert_not_called()


def test_ambiguous_first_turn_and_resolved_follow_up(router):
    generate, search = router
    generate.return_value = json.dumps({"action": "clarify", "text": "Quelle formation ?"})
    assert agent.respond(None, "Et les frais ?").status == "clarification_needed"
    search.assert_not_called()
    generate.return_value = json.dumps({"action": "search", "text": "Frais scolarité MBA ISB Tunis"})
    agent.respond(None, "Et les frais ?", history=[{"role": "user", "content": "Le MBA ISB"}])
    search.assert_called_once_with(None, "Et les frais ?", resolved_query="Frais MBA ISB")


@pytest.mark.parametrize("action,text", [
    ("reply", "Le prix est de 200 EUR."), ("reply", "Information [1]"), ("search", "prix"),
])
def test_official_request_preserves_details(router, action, text):
    generate, search = router
    question = "Bonjour ! Quel prix standard à l'IIT en 2026-2027 ?"
    generate.return_value = json.dumps(dict(action=action, text=text))
    agent.respond(None, question)
    search.assert_called_once_with(None, question, resolved_query=question)


def test_illegal_action_is_rejected(router):
    generate, search = router
    generate.return_value = '{"action":"enroll","text":"MBA"}'
    with pytest.raises(AppError) as error:
        agent.respond(None, "Inscris-moi")
    assert error.value.code == "LLM_INVALID_RESPONSE"
    search.assert_not_called()


def test_unspecified_iit_tariff_does_not_pick_a_foreign_rate(router):
    generate, search = router
    generate.return_value = json.dumps(dict(action="search", text="frais ingénieur IIT"))
    result = agent.respond(None, "Quel montant pour les frais de première année ingénieur à l'IIT ?")
    assert result.status == "clarification_needed"
    assert "standard" in result.answer and "NAU" in result.answer
    search.assert_not_called()
