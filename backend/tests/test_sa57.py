"""Opt-in, database-free evaluation of the local SA-57 corpus and chat model."""

import math
import os
import re
from functools import lru_cache
from pathlib import Path

import pytest

from app.core.config import Settings
from app.services import agent, document_chunking, document_retrieval, embeddings, grounded_answers
from app.services.document_extraction import extract_text
from app.services.fee_evidence import _MONEY, _amount

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.getenv("RUN_SA57") != "1", reason="Opt-in local Ollama evaluation")
# Document prefix and expected heading fragments, in question order.
TARGETS = [
    ("IIT_01", "Génie informatique"), ("IIT_01", "Génie civil"), ("IIT_04", "procédure"),
    ("ISB_03", "(ISB-MBA)"), ("ISB_03", "(ISB-MBA)"), ("ISB_04", "Traitement"),
    ("IIT_08", "informatique anglophone — 1re"), ("IIT_08", "préparatoire — 2e"),
    ("IIT_08", "architecture — 6e"), ("IIT_08", "francophone — 1re"),
    ("IIT_09", "industriel anglophone — 1re", "industriel francophone — 1re"),
    ("ISB_03", "(ISB-MBA)"),
]
PRICES = {7: {3100, 800, 2300, 1150}, 8: {3045, 2245}, 9: {3819.9}, 10: {1050}, 11: {2500, 2300}}


@pytest.fixture(scope="module")
def local_agent():
    settings = Settings(
        _env_file=None, ollama_base_url="http://127.0.0.1:11434", ollama_api_key=None,
        llm_model="qwen3.5:9b", embedding_model="qwen3-embedding:0.6b", ollama_think=False,
        llm_structured_temperature=0, llm_context_tokens=4096, llm_max_output_tokens=512,
        llm_tokenizer_model=None, chunk_tokens=400, chunk_overlap_tokens=60,
    )
    with pytest.MonkeyPatch.context() as patch:
        for service in (agent, document_chunking, document_retrieval, embeddings, grounded_answers):
            patch.setattr(service, "get_settings", lambda: settings)
        patch.setattr(agent, "get_system_prompt", lambda: settings.llm_system_prompt_path.read_text("utf8").strip())
        yield


@pytest.fixture(scope="module")
def replay(local_agent):
    corpus = sorted((ROOT / "database/seed").glob("*.docx"))
    assert len(corpus) == 15
    lines = (ROOT / "docs/Sprint 2/sa57-questions-rag.md").read_text("utf8").splitlines()
    questions = [line.split("|")[2].strip() for line in lines if re.match(r"^\| Q\d\d ", line)]
    assert len(questions) == 15
    with pytest.MonkeyPatch.context() as patch:
        hits = []
        for n, path in enumerate(corpus, 1):
            extracted = extract_text(path)
            assert extracted.status == "complete"
            for chunk in document_chunking.chunk_document(extracted, document_id=n, version=1):
                hits.append(dict(
                    chunk_id=len(hits) + 1, document_id=n, document_version=1, title=path.name,
                    content=chunk.content, heading_path=chunk.heading_path, metadata=chunk.metadata,
                    source_url=None, academic_year="2026-2027" if "Frais 2026-2027" in chunk.content else None,
                ))
        vectors = embeddings.embed([h["content"] for h in hits])
        @lru_cache
        def embed_query(query):
            return embeddings.embed([query])[0]

        patch.setattr(document_retrieval, "embed", lambda texts: [embed_query(q) for q in texts])

        def search(conn, vector, *, limit, institution, **kwargs):
            assert conn is None
            rows = []
            for hit, other in zip(hits, vectors, strict=True):
                if institution and not hit["title"].startswith(institution):
                    continue
                cosine = sum(a*b for a, b in zip(vector, other)) / (math.hypot(*vector) * math.hypot(*other))
                rows.append(dict(hit, similarity=cosine))
            return sorted(rows, key=lambda row: -row["similarity"])[:limit]

        patch.setattr(document_retrieval, "search_chunks", search)
        yield questions


def matches(passages, target):
    prefix, *labels = target
    return all(any(p.title.startswith(prefix) and label in p.heading_path for p in passages) for label in labels)


@pytest.mark.parametrize("index", range(12))
def test_retrieval(replay, index):
    hits = document_retrieval.retrieve_passages(None, replay[index])
    assert matches(hits, TARGETS[index]), [h.heading_path for h in hits]


@pytest.mark.parametrize("number", range(1, 16))
def test_answer(replay, number):
    result = agent.respond(None, replay[number - 1])
    assert not isinstance(result, str), result
    print(number, result.status, result.answer)
    if number > 12:
        assert result.status == "insufficient_evidence" and not result.sources
        return
    assert result.status == "answered" and matches(result.sources, TARGETS[number - 1]), result
    if number == 3:
        assert all(term in result.answer.lower() for term in ("dossier", "entretien", "cohorte")), result
    if number in PRICES:
        amounts = {_amount(m) for m in _MONEY.finditer(result.answer)}
        assert PRICES[number] <= {float(value) for value, currency in amounts if currency == "EUR"}


PROFILE = [{"role": "user", "content": "Je m'appelle Sami et j'aime les maths et la programmation."},
           {"role": "assistant", "content": "Enchanté Sami !"}]
MBA = [{"role": "user", "content": "Je regarde le MBA de l'ISB."},
       {"role": "assistant", "content": "D'accord, parlons du MBA de l'ISB."}]


@pytest.mark.parametrize("message,history,expected", [
    ("Salut, ça va ?", [], "reply"),
    ("Merci beaucoup !", MBA, "reply"),
    ("J’ai peur de choisir la mauvaise filière.", PROFILE, "reply"),
    ("Tu te souviens de ce que j’aime ?", PROFILE, "recall"),
    ("Et les frais ?", [], "clarify"),
    ("Et les frais ?", MBA, "search"),
    ("Bonjour ! Combien de temps dure le MBA de l’ISB ?", [], "search"),
])
def test_chat_route(local_agent, monkeypatch, message, history, expected):
    searches = []

    def search(conn, question, **kwargs):
        searches.append(question)
        return []

    monkeypatch.setattr(grounded_answers, "retrieve_passages", search)
    result = agent.respond(None, message, history=history)
    print(message, result, searches)
    if expected == "search":
        assert "tunis" not in searches[0].lower()
        assert len(searches) == 1 and "MBA" in searches[0].upper() and "ISB" in searches[0].upper()
    else:
        assert not searches
        if expected == "clarify":
            assert result.status == "clarification_needed"
        else:
            assert isinstance(result, str) and result.strip()
            if expected == "recall":
                assert "math" in result.lower() and "programm" in result.lower()


def reliability_turn(message, history=None):
    result = agent.respond(None, message, history=history or ())
    assert not isinstance(result, str), result
    if history is not None:
        history.extend(({"role": "user", "content": message}, {"role": "assistant", "content": result.answer}))
    print(message, result.status, result.answer, [source.title for source in result.sources])
    return result


def test_c08_unconfirmed_dates(replay):
    result = reliability_turn(
        "Quelles sont les dates semestrielles en première année de génie civil à l’IIT au barème standard 2026-2027 ?",
    )
    assert "confirm" in result.answer.lower() and not re.search(r"\b\d{1,2}/\d{1,2}/20\d{2}\b", result.answer)


def test_c09_presumed_currency(replay):
    result = reliability_turn(
        "Quel total annuel en première année de génie civil à l’IIT au barème standard 2026-2027 ?",
    )
    assert matches(result.sources, ("IIT_05", "Génie civil"))
    assert (5800, "TND") in {_amount(m) for m in _MONEY.finditer(result.answer)}


def test_c10_cycle_then_unverified_schedule(replay):
    question = ("Quel est le montant des deux tranches en deuxième année informatique anglophone "
                "à l’IIT pour un étranger en 2026-2027 ?")
    history = []
    result = reliability_turn(question, history)
    assert result.status == "clarification_needed" and all(s in result.answer for s in ("licence", "cycle ingénieur"))
    result = reliability_turn("Le cycle ingénieur.", history)
    assert result.status == "insufficient_evidence" and "incohérents" in result.answer
    assert matches(result.sources, ("IIT_08", "informatique anglophone — 2e"))
    assert not _MONEY.search(result.answer)
    result = reliability_turn(question.replace("informatique", "de licence informatique"))
    assert result.status == "answered" and matches(result.sources, ("IIT_09", "informatique anglophone — 2e"))
    assert {(1017, "EUR"), (1018, "EUR")} <= {_amount(m) for m in _MONEY.finditer(result.answer)}


def test_c11_c12_c13_conversation(replay):
    history = []
    for message, expected_prices, prefixes in (
        ("Quel tarif annuel en première année de génie informatique francophone à l’IIT pour un diplômé "
         "NAU 2025-2026 en 2026-2027 ?", {6800}, {"IIT_10"}),
        ("Quel tarif annuel pour le même cursus au barème standard ?", {7800}, {"IIT_05"}),
        ("Quelle est la différence entre ces deux barèmes ?", {6800, 7800}, {"IIT_05", "IIT_10"}),
    ):
        result = reliability_turn(message, history)
        assert result.status == "answered"
        assert {source.title[:6] for source in result.sources} == prefixes
        assert expected_prices <= {value for value, currency in map(_amount, _MONEY.finditer(result.answer))
                                   if currency == "TND"}


def test_c14_unavailable_isb_tuition(replay):
    result = reliability_turn("Combien coûte une licence de gestion à l’ISB en 2026-2027 ?")
    assert result.status == "insufficient_evidence" and not result.sources and not _MONEY.search(result.answer)


def test_c15_progressive_clarification(replay):
    history = []
    for message in (
        "Quel prix en première année du cycle ingénieur à l’IIT en 2026-2027 ?",
        "Génie informatique.", "Le barème standard.",
    ):
        result = reliability_turn(message, history)
        assert result.status == "clarification_needed" and result.answer.count("?") == 1 and not result.sources
    result = reliability_turn("Francophone.", history)
    assert result.status == "answered" and matches(result.sources, ("IIT_05", "Génie informatique"))
    assert (7800, "TND") in {_amount(m) for m in _MONEY.finditer(result.answer)}
