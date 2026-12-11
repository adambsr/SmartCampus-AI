"""Opt-in SA-54 checks against local Ollama with fixed, synthetic SA-53 passages."""

import os
import re

import pytest

from app.core.config import Settings
from app.services import grounded_answers as service
from app.services.document_retrieval import RetrievedPassage

pytestmark = pytest.mark.skipif(
    os.getenv("RUN_SA54_OLLAMA") != "1", reason="RUN_SA54_OLLAMA not enabled",
)

ATLAS = "Le programme Atlas commence le 14 septembre 2027. Ses frais de scolarité sont de 7 613 TND."
BOREAL = "Le programme Boréal commence le 3 octobre 2027. Ses frais de scolarité sont de 8 924 TND."
CONFLICT = "Le programme Atlas commence le 21 septembre 2027."
HISTORY = (
    {"role": "user", "content": "Quand commence le programme Atlas ?"},
    {"role": "assistant", "content": "Le programme Atlas commence le 14 septembre 2027 [1]."},
)
AMBIGUOUS_HISTORY = (
    {"role": "user", "content": "Je compare les programmes Atlas et Boréal."},
    {"role": "assistant", "content": "Atlas commence en septembre [1] et Boréal en octobre [2]."},
)


def evidence(reference, title, content):
    return RetrievedPassage(reference, content, 0.8, reference, 1, title, "Calendrier", None, None, None)


@pytest.fixture
def local_ollama(monkeypatch):
    settings = Settings(
        _env_file=None, ollama_base_url="http://127.0.0.1:11434",
        llm_model="qwen3.5:9b", ollama_think=False, llm_timeout_seconds=240,
        llm_context_tokens=4096, llm_max_output_tokens=512, ollama_api_key=None,
        llm_history_turns=8,
    )
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    searches = []

    def ask(question, *, history=(), conflicting=False):
        def retrieve(conn, text, **filters):
            searches.append(text)
            passages = [evidence(1, "Calendrier Atlas", ATLAS), evidence(2, "Calendrier Boréal", BOREAL)]
            if conflicting:
                passages.append(evidence(3, "Avis Atlas", CONFLICT))
            return passages

        monkeypatch.setattr(service, "retrieve_passages", retrieve)
        return service.answer_question(None, question, history=history)

    return ask, searches


@pytest.mark.parametrize("question,history,conflicting,status,sources,phrases", [
    pytest.param("Et quels sont ses frais ?", HISTORY, False,
                 "answered", {1}, (r"7\s?613",), id="clear-follow-up"),
    pytest.param("Quand commence le programme Atlas ?", AMBIGUOUS_HISTORY, False,
                 "answered", {1}, (r"14 septembre 2027",), id="explicit-question-after-comparison"),
    pytest.param("Et quels sont ses frais ?", AMBIGUOUS_HISTORY, False,
                 "clarification_needed", set(), (r"Atlas", r"Boréal"), id="ambiguous-follow-up"),
    pytest.param("Quand commence le programme Atlas et quelle est la couleur de son badge ?",
                 HISTORY, False, "answered", {1}, (r"14 septembre 2027", r"badge", r"pas|aucun|inconnue"),
                 id="partial-answer"),
    pytest.param("Quelle est la couleur du badge du programme Atlas ?", HISTORY, False,
                 "insufficient_evidence", set(), (), id="no-evidence"),
    pytest.param("À quelle date commence le programme Atlas ?", (), True,
                 "insufficient_evidence", {1, 3}, (r"14 septembre", r"21 septembre"), id="conflicting-dates"),
])
def test_grounding_decision(local_ollama, question, history, conflicting, status, sources, phrases):
    ask, searches = local_ollama
    result = ask(question, history=history, conflicting=conflicting)
    assert result.status == status, result
    assert {source.document_id for source in result.sources} == sources, result
    assert all(re.search(phrase, result.answer, re.IGNORECASE) for phrase in phrases), result
    if status == "clarification_needed":
        assert not searches
    else:
        assert len(searches) == 1 and "Atlas" in searches[0], searches


def test_ambiguity_names_programs_absent_from_prompt_examples(local_ollama):
    ask, searches = local_ollama
    result = ask("Et quels sont ses frais ?", history=(
        {"role": "user", "content": "Je compare les programmes Heliovance et Nevolis."},
        {"role": "assistant", "content": "Heliovance commence en septembre et Nevolis en octobre."},
    ))
    assert result.status == "clarification_needed", result
    assert all(name in result.answer for name in ("Heliovance", "Nevolis")), result
    assert not searches
