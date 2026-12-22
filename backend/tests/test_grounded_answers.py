import json
from datetime import datetime, timezone
from unittest.mock import Mock

import pytest
from psycopg.pq import TransactionStatus
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from app.core.config import Settings
from app.core.errors import AppError
from app.services import grounded_answers as service
from app.services.document_retrieval import RetrievedPassage


def idle_connection():
    conn = Mock()
    conn.info.transaction_status = TransactionStatus.IDLE
    return conn


def passage(number, content, *, academic_year=None):
    return RetrievedPassage(number, content, 0.8, number + 10, 2, f"Programme {number}",
                            "Calendrier", 2, 3, f"https://example.com/{number}", academic_year)


def draft(evidence, answer):
    return json.dumps({"evidence": evidence, "answer": answer})


def resolution(programs, *, query=None, clarification=None):
    return json.dumps({
        "program_candidates": programs, "search_query": query, "clarification_question": clarification,
    })


@pytest.fixture
def dependencies(monkeypatch):
    model = Mock()
    retrieve = Mock(return_value=[])
    settings = Settings(_env_file=None, llm_context_tokens=4096, llm_max_output_tokens=512, llm_history_turns=4)
    monkeypatch.setattr(service, "get_settings", lambda: settings)
    monkeypatch.setattr(service, "OllamaChatModel", lambda settings: model)
    monkeypatch.setattr(service, "retrieve_passages", retrieve)
    monkeypatch.setattr(service, "get_llm_tokenizer", lambda settings: None)
    return model, retrieve


@pytest.mark.parametrize(("evidence", "answer", "academic_year"), [
    ("Le programme commence le 14 septembre 2026.",
     "Le programme a commencé le 14 septembre 2026", "2026-2027"),
    ("Le programme commence le 11 décembre 2026.", "Le programme commence aujourd’hui", None),
    ("Le programme commence le 14 septembre.", "Le programme débute le 14 septembre, sans année indiquée", None),
])
def test_answer_prompt_uses_campus_date_and_official_evidence(monkeypatch, dependencies, evidence, answer, academic_year):
    model, retrieve = dependencies
    clock = Mock()
    # December 10 in UTC is already December 11 in Tunis.
    clock.now.side_effect = datetime(2026, 12, 10, 23, 30, tzinfo=timezone.utc).astimezone
    monkeypatch.setattr(service, "datetime", clock)
    retrieve.return_value = [passage(1, evidence, academic_year=academic_year)]
    model.generate_json.return_value = draft("supported", f"{answer} [1].")
    conn = idle_connection()
    result = service.answer_question(conn, "When does it start and what does it cost?", institution="IIT")
    retrieve.assert_called_once_with(conn, "When does it start and what does it cost?",
                                     institution="IIT", program_code=None, document_types=None)
    messages, schema = model.generate_json.call_args.args
    prompt = json.loads(messages[-1]["content"])
    assert prompt["aujourd_hui"] == "2026-12-11"
    assert prompt["passages"] == [{"reference": 1, "titre": "Programme 1",
                                   "annee_academique": academic_year, "texte": evidence}]
    assert service.LANGUAGE_INSTRUCTION in messages[0]["content"]
    assert "Compare complete dates against aujourd_hui" in messages[0]["content"]
    assert "state what is missing in a separate sentence" in messages[0]["content"]
    assert schema["required"] == ["evidence", "answer"]
    assert result.answer == f"{answer} [1]."
    assert result.sources[0].document_id == 11 and result.sources[0].page_end == 3


def test_conflicting_evidence_returns_both_citations(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Frais : 800 DT."), passage(2, "Frais : 900 DT.")]
    model.generate_json.return_value = draft("conflicting", "Tarif de 800 DT [1]. Tarif de 900 DT [2].")
    result = service.answer_question(idle_connection(), "Quels sont les frais ?")
    assert result.status == "insufficient_evidence"
    assert [source.reference for source in result.sources] == [1, 2]
    assert "800 DT [1]." in result.answer and "900 DT [2]." in result.answer


def test_grounded_evidence_budget_uses_tokens_instead_of_utf8_bytes(monkeypatch, dependencies):
    model, retrieve = dependencies
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    monkeypatch.setattr(service, "get_llm_tokenizer", lambda settings: tokenizer)
    evidence = "Échéance " * 200
    retrieve.return_value = [passage(1, evidence), passage(2, evidence)]
    model.generate_json.return_value = draft("supported", "La réponse [2].")

    result = service.answer_question(idle_connection(), "Quelles sont les échéances ?")

    user_message = model.generate_json.call_args.args[0][-1]
    assert len(json.loads(user_message["content"])["passages"]) == 2
    assert result.sources[0].document_id == 12


def test_follow_up_searches_the_resolved_question(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Atlas : 800 DT.")]
    model.generate_json.side_effect = [
        resolution(["Atlas"], query="Quels sont les frais du programme Atlas ?"),
        draft("supported", "Les frais sont de 800 DT [1]."),
    ]
    result = service.answer_question(idle_connection(), "Et les frais ?", history=(
        {"role": "user", "content": "Je voudrais en savoir plus sur Atlas."},
        {"role": "assistant", "content": "Atlas commence en septembre."},
    ))
    assert retrieve.call_args.args[1] == "Quels sont les frais du programme Atlas ?"
    assert result.status == "answered"
    resolver_call, generation = model.generate_json.call_args_list
    assert service.LANGUAGE_INSTRUCTION in resolver_call.args[0][0]["content"]
    payload = json.loads(generation.args[0][-1]["content"])
    assert payload["question"] == "Et les frais ?"
    assert payload["question_reformulee"] == "Quels sont les frais du programme Atlas ?"
    assert all("Atlas commence en septembre." not in message["content"] for message in generation.args[0])


def test_follow_up_reuses_user_scopes_missing_from_the_resolver_query(dependencies):
    model, retrieve = dependencies
    model.generate_json.return_value = resolution(["MBA"], query="Quels sont les frais du MBA ?")
    service.answer_question(
        None, "Et les frais ?", history=(
            {"role": "user", "content": "Je regarde le MBA anglophone de l’ISB en 2026-2027."},
            {"role": "assistant", "content": "Il coûterait 3200 EUR."},
        ),
    )
    query = retrieve.call_args.args[1]
    assert all(term in query for term in ("MBA", "ISB", "anglophone", "2026-2027"))
    assert "3200" not in query


def test_ambiguous_follow_up_asks_for_clarification_without_search(dependencies):
    model, retrieve = dependencies
    model.generate_json.return_value = resolution(
        ["Atlas", "Boréal", "Céleste"], clarification="Parlez-vous d’Atlas, de Boréal ou de Céleste ?",
    )
    result = service.answer_question(idle_connection(), "Et les frais ?", history=(
        {"role": "user", "content": "Je compare Atlas et Boréal."},
    ))
    assert result.status == "clarification_needed"
    assert result.answer == "Parlez-vous du programme Atlas ou Boréal ?" and not result.sources
    retrieve.assert_not_called()


@pytest.mark.parametrize("question,search", [
    ("Et ses frais ?", "Et ses frais ? (Solunexa 94faa17b)"),
    ("Quand commence Solunexa 94faa17b et quelle est la couleur du badge ?",
     "Quand commence Solunexa 94faa17b et quelle est la couleur du badge ?"),
    ("Quelle est la couleur du badge de Solunexa 94faa17b ?",
     "Quelle est la couleur du badge de Solunexa 94faa17b ?"),
])
def test_clarification_does_not_block_one_confirmed_program(dependencies, question, search):
    model, retrieve = dependencies
    model.generate_json.return_value = resolution(
        ["Solunexa 94faa17b", "SOLUNEXA 94FAA17B", "Autre programme"],
        clarification="Parlez-vous de Solunexa 94faa17b ou d’un autre programme ?",
    )
    answer = service.answer_question(idle_connection(), question, history=(
        {"role": "user", "content": "Quand commence Solunexa 94faa17b ?"},
    ))
    assert retrieve.call_args.args[1].casefold() == search.casefold()
    assert answer.status == "insufficient_evidence"


def test_explicit_program_takes_priority_over_older_alternatives(dependencies):
    model, retrieve = dependencies
    model.generate_json.return_value = resolution(
        ["Atlas", "Boréal"], query="Quels sont les frais d’Atlas ?",
        clarification="Parlez-vous du programme Atlas ou Boréal ?",
    )
    question = "Quels sont les frais du programme Boréal ?"
    service.answer_question(idle_connection(), question, history=(
        {"role": "user", "content": "Je compare Atlas et Boréal."},
    ))
    assert retrieve.call_args.args[1] == question


def test_follow_up_can_ask_for_a_program_when_none_is_known(dependencies):
    model, retrieve = dependencies
    model.generate_json.return_value = resolution([], clarification="De quel programme parlez-vous ?")
    answer = service.answer_question(idle_connection(), "Et ses frais ?", history=(
        {"role": "user", "content": "Bonjour."},
    ))
    assert answer.status == "clarification_needed"
    assert answer.answer == "De quel programme parlez-vous ?"
    retrieve.assert_not_called()


@pytest.mark.parametrize("reply", [
    resolution([]),
    resolution(["Atlas", "Boréal"], clarification="Atlas [1] ou Boréal ?"),
    resolution([""], query="Frais Atlas"),
])
def test_invalid_resolution_stops_before_retrieval(dependencies, reply):
    model, retrieve = dependencies
    model.generate_json.return_value = reply
    with pytest.raises(AppError) as error:
        service.answer_question(idle_connection(), "Et les frais ?", history=(
            {"role": "user", "content": "Je compare Atlas et Boréal."},
        ))
    assert error.value.code == "LLM_INVALID_RESPONSE"
    retrieve.assert_not_called()


def test_missing_evidence_omits_unrelated_claim_and_citation(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Atlas commence en septembre.")]
    model.generate_json.return_value = draft("missing", "Atlas commence en septembre [1].")
    result = service.answer_question(idle_connection(), "Quelle est la couleur du badge Atlas ?")
    assert result.status == "insufficient_evidence"
    assert result.answer == service.NO_EVIDENCE_ANSWER
    assert not result.sources


def test_partial_evidence_keeps_the_supported_detail(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Atlas commence en septembre.")]
    model.generate_json.return_value = draft("partial", "Atlas commence en septembre [1]. Les frais ne sont pas indiqués.")
    result = service.answer_question(idle_connection(), "Quand commence Atlas et quels sont les frais ?")
    assert result.status == "answered"
    assert result.answer == "Atlas commence en septembre [1]. Les frais ne sont pas indiqués."
    assert [source.reference for source in result.sources] == [1]


def test_zero_passages_returns_french_fallback_without_generation(dependencies):
    model, _ = dependencies
    result = service.answer_question(idle_connection(), "What are the fees?")
    assert result.status == "insufficient_evidence"
    assert result.answer == "Les documents consultés ne permettent pas de répondre à cette question."
    assert not result.sources
    model.generate_json.assert_not_called()


@pytest.mark.parametrize("reply", [
    draft("supported", "Date inconnue."),
    draft("supported", "Début en septembre [2]."),
    draft("missing", "Les documents sont incomplets [0]."),
    draft("conflicting", "Il y a un conflit [1] et [1]."),
    "incomplete json",
])
def test_invalid_model_reply_is_a_service_error(dependencies, reply):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Début en septembre.")]
    model.generate_json.return_value = reply
    with pytest.raises(AppError) as error:
        service.answer_question(idle_connection(), "Quand commence la formation ?")
    assert error.value.code == "LLM_INVALID_RESPONSE"


def test_provider_failure_propagates(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Début en septembre.")]
    model.generate_json.side_effect = AppError("LLM_TIMEOUT", "Timeout", 504)
    with pytest.raises(AppError) as error:
        service.answer_question(idle_connection(), "Quand commence la formation ?")
    assert error.value.code == "LLM_TIMEOUT"


def test_retries_unverified_amount_without_changing_original_source(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Total 3 100,000 EUR")]
    model.generate_json.side_effect = [
        draft("supported", "Le montant est de 3 100 000 EUR [1]."),
        draft("supported", "Le montant est de 3100 EUR [1]."),
    ]
    answer = service.answer_question(None, "Combien ?")
    assert model.generate_json.call_count == 2
    assert "3100 EUR" in model.generate_json.call_args.args[0][-1]["content"]
    assert answer.answer == "Le montant est de 3100 EUR [1]."
    assert retrieve.return_value[0].content == "Total 3 100,000 EUR"


@pytest.mark.parametrize("reply", [
    draft("partial", "Les frais ne sont pas disponibles."),
    draft("supported", "Le montant est de 3100 TND [1]."),
    draft("supported", "Le paiement est prévu le 30 avril 2028 [1]."),
])
def test_unsupported_amount_or_date_and_empty_partial_abstain(dependencies, reply):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Total 3 100,000 EUR. Paiement le 30/04/2027.")]
    model.generate_json.return_value = reply
    answer = service.answer_question(None, "Combien et quand ?")
    assert answer.status == "insufficient_evidence" and not answer.sources


def test_unrelated_background_after_missing_detail_does_not_count(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Le MBA est proposé à Sfax.")]
    model.generate_json.return_value = draft(
        "partial", "Les passages fournis ne mentionnent pas les salles. Le MBA est proposé à Sfax [1].",
    )
    answer = service.answer_question(None, "Où sont les salles du MBA ?")
    assert answer.status == "insufficient_evidence" and not answer.sources


def test_c09_currency_caveat_is_required_after_retry(dependencies):
    model, retrieve = dependencies
    retrieve.return_value = [passage(1, "Montant annuel total 5 960,000 TND (devise présumée).")]
    model.generate_json.return_value = draft("supported", "Le montant annuel est de 5960 TND [1].")
    result = service.answer_question(None, "Quel est le total annuel pour le génie civil au barème standard à l’IIT ?")
    assert result.status == "insufficient_evidence" and not result.sources
    assert model.generate_json.call_count == 2
    prompt = json.loads(model.generate_json.call_args.args[0][-1]["content"])
    assert "5960 TND (devise présumée)" in prompt["passages"][0]["texte"]


def test_q03_prompt_keeps_procedure_steps_with_cohort_uncertainty(dependencies):
    model, retrieve = dependencies
    procedure = "Le concours sur dossier et l’entretien sont mentionnés. Le test dépend de la cohorte."
    retrieve.return_value = [passage(1, procedure)]
    model.generate_json.return_value = draft(
        "supported", "Le dossier et l’entretien sont mentionnés [1]. Le test reste à confirmer selon la cohorte [1].",
    )
    result = service.answer_question(None, "Le test d’admission est-il toujours confirmé ?")
    messages = model.generate_json.call_args.args[0]
    assert "documented selection steps and which requirement is uncertain" in messages[0]["content"]
    assert json.loads(messages[-1]["content"])["passages"][0]["texte"] == procedure
    assert result.status == "answered" and result.sources[0].reference == 1
