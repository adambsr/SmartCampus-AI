"""Opt-in, database-free evaluation of the local SA-57 corpus and chat model."""

import math
import os
import re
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
        queries = {q: embeddings.embed([q])[0] for q in questions}
        patch.setattr(document_retrieval, "embed", lambda texts: [queries[q] for q in texts])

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

    def search(conn, question, *, resolved_query):
        searches.append(resolved_query)
        return grounded_answers.GroundedAnswer(status="insufficient_evidence", answer="Test")

    monkeypatch.setattr(grounded_answers, "answer_question", search)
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
