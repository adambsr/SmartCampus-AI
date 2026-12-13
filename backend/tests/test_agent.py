import json
from unittest.mock import Mock

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import agent, document_retrieval, grounded_answers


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
    history = [{"role": "user", "content": "Le MBA ISB"}]
    agent.respond(None, "Et les frais ?", history=history)
    search.assert_called_once_with(None, "Et les frais ?", history=history)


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
    result = agent.respond(None, "Quel montant pour les frais de première année de génie civil à l'IIT ?")
    assert result.status == "clarification_needed"
    assert "standard" in result.answer and "NAU" in result.answer
    search.assert_not_called()


@pytest.mark.parametrize("question", [
    "Salut, ça va ?", "Merci beaucoup !", "Tu te souviens de ce que j’aime ?",
    "J’ai peur de choisir la mauvaise filière.",
])
def test_social_turns_stay_direct_after_official_discussion(router, question):
    generate, search = router
    generate.return_value = json.dumps(dict(action="reply", text="Réponse conversationnelle."))
    history = [{"role": "user", "content": "Quel est le prix du MBA de l’ISB ?"}]
    assert agent.respond(None, question, history=history) == "Réponse conversationnelle."
    search.assert_not_called()


def test_reference_without_official_words_cannot_accept_direct_reply(router):
    generate, search = router
    generate.return_value = json.dumps(dict(action="reply", text="Elle est obligatoire chaque année."))
    history = [{"role": "user", "content": "Parlons des admissions au MBA de l’ISB."}]
    agent.respond(None, "Et pour la suite ?", history=history)
    search.assert_called_once_with(None, "Et pour la suite ?", history=history)


def test_saved_grounding_status_protects_implicit_follow_up(router):
    generate, search = router
    generate.return_value = _routing_reply("C’est toujours obligatoire.")
    history = [
        {"role": "user", "content": "Et la suite ?"},
        {"role": "assistant", "content": "La procédure dépend de la cohorte.", "grounding_status": "answered"},
    ]
    question = "Et dans mon cas ?"
    agent.respond(None, question, history=history)
    search.assert_called_once_with(None, question, history=history)


@pytest.fixture
def grounded_route(monkeypatch):
    settings = Settings(_env_file=None, llm_context_tokens=8192)
    model = Mock()
    search = Mock()
    for service in (agent, document_retrieval, grounded_answers):
        monkeypatch.setattr(service, "get_settings", lambda: settings)
    for service in (agent, grounded_answers):
        monkeypatch.setattr(service, "OllamaChatModel", lambda _: model)
        monkeypatch.setattr(service, "get_llm_tokenizer", lambda _: None)
    monkeypatch.setattr(document_retrieval, "embed", lambda _: [[1.0]])
    monkeypatch.setattr(document_retrieval, "search_chunks", search)
    return model.generate_json, search


def _row(number, heading, text):
    return {
        "chunk_id": number, "document_id": number, "document_version": 1,
        "title": f"Document officiel {number}", "heading_path": heading, "content": f"{heading}\n{text}",
        "metadata": {}, "source_url": None, "similarity": 0.8, "academic_year": "2026-2027",
    }


def _routing_reply(text="Les deux conditions sont identiques."):
    return json.dumps(dict(action="reply", text=text))


def _draft(answer, *, evidence="supported"):
    return json.dumps(dict(evidence=evidence, answer=answer))


def _exchange(history, question, answer):
    return [*history, {"role": "user", "content": question}, {"role": "assistant", "content": answer}]


def test_c11_c12_c13_retrieve_both_categories_after_incorrect_direct_reply(grounded_route):
    generate, search = grounded_route
    nau = "IIT — Frais > Génie informatique francophone — 1re année — diplômés NAU 2025-2026 (TND présumé)"
    standard = "IIT — Frais > Génie informatique francophone — 1re année — barème standard (TND présumé)"
    search.return_value = [
        _row(1, standard, "Montant annuel total 7 450,000 TND."),
        _row(2, nau, "Montant annuel total 6 250,000 TND."),
        _row(3, standard.replace("1re", "2e"), "Montant annuel total 8 000,000 TND."),
    ]
    first = "Quel tarif annuel en première année de génie informatique francophone à l’IIT en 2026-2027 pour un diplômé NAU 2025-2026 ?"
    second = "Quel tarif annuel pour le même cursus au barème standard ?"
    third = "Quelle est la différence ?"
    generate.side_effect = [
        _routing_reply(), _draft("Le tarif NAU est de 6250 TND [1]."),
        _draft("Le tarif NAU est de 6250 TND (devise présumée) [1]."),
        _routing_reply(), _draft("Le tarif standard est de 7450 TND (devise présumée) [1]."),
        _routing_reply(),
        _draft("Le barème standard est de 7450 TND (devise présumée) [1]. "
               "Le barème NAU est de 6250 TND (devise présumée) [2]. "
               "L’écart est de 1200 TND (devise présumée) [1][2]."),
    ]
    one = agent.respond(None, first)
    assert one.status == "answered" and one.sources[0].document_id == 2
    history = _exchange([], first, "C’est de 99 000 USD pour un établissement sans rapport.")
    two = agent.respond(None, second, history=history)
    assert two.status == "answered" and two.sources[0].document_id == 1
    history = _exchange(history, second, two.answer)
    three = agent.respond(None, third, history=history)
    assert three.status == "answered" and {source.document_id for source in three.sources} == {1, 2}
    prompt = json.loads(generate.call_args.args[0][-1]["content"])
    query = prompt["question_reformulee"]
    assert all(term in query for term in ("NAU 2025-2026", "standard", "francophone", "IIT", "2026-2027"))
    assert "99 000" not in query
    assert all(call.kwargs["institution"] == "IIT" for call in search.call_args_list)


def test_c10_clarifies_cycle_then_cites_the_unverified_schedule(grounded_route):
    generate, search = grounded_route
    heading = "IIT — Frais > {} informatique anglophone — 2e année — étudiants étrangers (EUR) — 2026-2027"
    search.return_value = [
        _row(1, heading.format("Licence"), "Paiement semestriel : 1017 EUR et 1018 EUR."),
        _row(2, heading.format("Cycle ingénieur"),
             "Montant annuel total 3200 EUR. Échéancier semestriel : montants incohérents dans le PDF. "
             "Aucun montant de tranche validé."),
    ]
    generate.return_value = _routing_reply()
    question = "Quel est le montant des deux tranches en deuxième année informatique anglophone à l’IIT pour un étudiant international en 2026-2027 ?"
    first = agent.respond(None, question)
    assert first.status == "clarification_needed" and not first.sources
    assert "licence" in first.answer and "cycle ingénieur" in first.answer
    second = agent.respond(None, "Le cycle ingénieur.", history=_exchange([], question, first.answer))
    assert second.status == "insufficient_evidence" and second.sources[0].document_id == 2
    assert "incohérents" in second.answer and "EUR" not in second.answer
    explicit = agent.respond(None, question.replace("informatique", "du cycle ingénieur informatique"))
    assert explicit == second
    established = [{"role": "user", "content": "Je suis en cycle ingénieur informatique anglophone à l’IIT."}]
    assert agent.respond(None, question, history=established) == second
    assert generate.call_count == 4


def test_c08_semestrial_dates_do_not_reuse_monthly_dates(grounded_route):
    generate, search = grounded_route
    generate.return_value = _routing_reply("Les paiements ont lieu en octobre.")
    search.return_value = [_row(
        1, "IIT — Frais > Génie civil — 1re année — barème standard (TND présumé)",
        "Montant annuel total 5800 TND. Paiement mensuel : 500 TND le 15/10/2026. "
        "Échéancier semestriel : dates non confirmées pour 2026-2027.",
    )]
    question = "Quelles sont les dates semestrielles en première année de génie civil à l’IIT au barème standard ?"
    result = agent.respond(None, question)
    assert result.status == "insufficient_evidence" and result.sources[0].document_id == 1
    assert "restent à confirmer" in result.answer and "octobre" not in result.answer


def test_c15_clarifies_programme_track_and_category_before_price(grounded_route):
    generate, search = grounded_route
    heading = "IIT — Frais > Génie informatique {} — 1re année — barème standard (TND présumé)"
    search.return_value = [
        _row(1, heading.format("francophone"), "Montant annuel total 7450 TND."),
        _row(2, heading.format("anglophone"), "Montant annuel total 8910 TND."),
    ]
    generate.side_effect = [*[_routing_reply()] * 4, _draft("Le tarif est de 7450 TND (devise présumée) [1].")]
    history = []
    for question, expected in [
        ("Quel prix en première année du cycle ingénieur à l’IIT en 2026-2027 ?", "quelle filière"),
        ("Génie informatique.", "Quel barème"),
        ("Le barème standard.", "francophone"),
    ]:
        result = agent.respond(None, question, history=history)
        assert result.status == "clarification_needed" and not result.sources
        assert expected in result.answer and result.answer.count("?") == 1
        history = _exchange(history, question, result.answer)
    result = agent.respond(None, "Francophone.", history=history)
    assert result.status == "answered" and result.sources[0].document_id == 1
    assert search.call_count == 2


def test_c14_unavailable_isb_tuition_is_not_taken_from_iit(grounded_route):
    generate, search = grounded_route
    isb = _row(1, "ISB — Licence de gestion", "La formation est proposée à l’ISB.")
    iit = _row(2, "IIT — Frais > Licence de gestion", "Montant annuel total 4200 TND.")
    search.side_effect = lambda *args, institution, **kwargs: [isb] if institution == "ISB" else [iit]
    generate.side_effect = [_routing_reply(), _draft("Le tarif est de 4200 TND [1]."),
                            _draft("Le tarif est de 4200 [1].")]
    answer = agent.respond(None, "Combien coûte une licence de gestion à l’ISB en 2026-2027 ?")
    assert answer.status == "insufficient_evidence" and not answer.sources
    assert "4200" not in answer.answer
    assert search.call_args.kwargs["institution"] == "ISB"
