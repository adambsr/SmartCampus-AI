from unittest.mock import MagicMock, Mock

import psycopg
import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import document_retrieval, embeddings, grounded_answers


def hit(chunk_id, document_id, content, similarity, **extra):
    return {
        "chunk_id": chunk_id,
        "document_id": document_id,
        "document_version": 2,
        "title": f"Document {document_id}",
        "content": content,
        "similarity": similarity,
        "heading_path": None,
        "metadata": {},
        "source_url": None,
        **extra,
    }


def test_retrieval_preserves_rank_and_provenance(monkeypatch):
    settings = Settings(_env_file=None, embedding_model="test-embedding-model")
    monkeypatch.setattr(document_retrieval, "get_settings", lambda: settings)
    embed = Mock(return_value=[[1.0]])
    search = Mock(return_value=[
        hit(1, 10, "Document passage", 0.90, heading_path="Admissions > Dates",
            metadata={"page_start": 4, "page_end": 5}, source_url="https://example.com/admissions"),
        hit(2, 10, " Document\npassage ", 0.89),
        hit(3, 20, "Document passage", 0.85),
        hit(4, 10, "Different passage", 0.80),
        hit(5, 30, "Lower ranked", 0.75),
    ])
    monkeypatch.setattr(document_retrieval, "embed", embed)
    monkeypatch.setattr(document_retrieval, "search_chunks", search)
    conn = Mock()

    passages = document_retrieval.retrieve_passages(
        conn, "  Quelle est la date ?  ", institution="IIT", program_code="GI",
        document_types=["registration"],
    )

    embed.assert_called_once_with(["Quelle est la date ?"])
    search.assert_called_once_with(
        conn, [1.0], limit=document_retrieval.SEARCH_CANDIDATE_LIMIT, institution="IIT",
        program_code="GI", document_types=["registration"], embedding_model="test-embedding-model",
    )
    assert [passage.chunk_id for passage in passages] == [1, 3, 4]
    assert passages[0] == document_retrieval.RetrievedPassage(
        chunk_id=1, content="Document passage", similarity=0.90, document_id=10,
        document_version=2, title="Document 10", heading_path="Admissions > Dates",
        page_start=4, page_end=5, source_url="https://example.com/admissions",
    )
    assert passages[1].page_start is None and passages[1].source_url is None


def test_retrieval_returns_no_passages_when_search_is_empty(monkeypatch):
    monkeypatch.setattr(document_retrieval, "embed", Mock(return_value=[[1.0]]))
    monkeypatch.setattr(document_retrieval, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_retrieval, "search_chunks", Mock(return_value=[]))
    assert document_retrieval.retrieve_passages(Mock(), "Question") == []


def test_blank_question_is_rejected_before_search(monkeypatch):
    search = Mock()
    monkeypatch.setattr(document_retrieval, "embed", embeddings.embed)
    monkeypatch.setattr(document_retrieval, "search_chunks", search)
    with pytest.raises(AppError) as error:
        document_retrieval.retrieve_passages(Mock(), " \n ")
    assert error.value.code == "INVALID_EMBEDDING_INPUT"
    search.assert_not_called()


@pytest.mark.parametrize(("stage", "failure"), [
    ("embed", AppError("EMBEDDING_UNAVAILABLE", "Unavailable", 503)),
    ("search_chunks", psycopg.OperationalError("database unavailable")),
])
def test_retrieval_propagates_service_errors(monkeypatch, stage, failure):
    monkeypatch.setattr(document_retrieval, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_retrieval, "embed", Mock(return_value=[[1.0]]))
    monkeypatch.setattr(document_retrieval, stage, Mock(side_effect=failure))
    with pytest.raises(type(failure)) as error:
        document_retrieval.retrieve_passages(Mock(), "Question")
    assert error.value is failure


@pytest.mark.parametrize("campus,expected", [("IIT", "IIT"), ("isb", "ISB"), ("IIT et ISB", None)])
def test_selects_both_first_year_tracks_and_scopes_one_institution(monkeypatch, campus, expected):
    monkeypatch.setattr(document_retrieval, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_retrieval, "embed", Mock(return_value=[[1.0]]))
    search = Mock(return_value=[
        hit(i, 31, str(i), 0.9, heading_path=f"Frais étrangers > {track} — {year} année")
        for i, (track, year) in enumerate([
            ("anglophone", "1re"), ("anglophone", "2e"), ("anglophone", "3e"), ("francophone", "1re")
        ], 1)
    ])
    monkeypatch.setattr(document_retrieval, "search_chunks", search)
    result = document_retrieval.retrieve_passages(
        None, f"Frais étranger en première année anglophone puis francophone à {campus} ?",
    )
    assert [p.chunk_id for p in result] == [1, 4]
    assert search.call_args.kwargs["institution"] == expected


def test_checks_all_applicable_published_tariff_headings_before_similarity_search(monkeypatch):
    conn = MagicMock()
    from psycopg.pq import TransactionStatus
    conn.info.transaction_status = TransactionStatus.IDLE
    monkeypatch.setattr(document_retrieval, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(grounded_answers, "get_llm_tokenizer", lambda _: None)
    embed = Mock()
    monkeypatch.setattr(document_retrieval, "embed", embed)
    headings = [
        f"Frais > {subject} — 2e année — étudiants étrangers — {period}"
        for subject, period in [
            ("Licence robotique anglophone", "2026-2027"),
            ("Cycle ingénieur robotique anglophone", "2026-2027"),
            ("Cycle ingénieur robotique anglophone", "2025-2026"),
            ("Cycle préparatoire scientifique anglophone", "2026-2027"),
        ]
    ]
    conn.execute.return_value.fetchall.side_effect = [[
        {"heading_path": heading, "academic_year": None} for heading in headings
    ]]
    result = grounded_answers.answer_question(
        conn, "Frais de deuxième année en robotique anglophone à l’IIT, étudiant étranger, en 2026-2027 ?",
    )
    assert result.status == "clarification_needed"
    assert "licence" in result.answer and "cycle ingénieur" in result.answer and "préparatoire" not in result.answer
    assert "publication_status = 'published'" in conn.execute.call_args.args[0]
    assert conn.execute.call_args.args[1][1] == "IIT"
    embed.assert_not_called()


def test_admission_test_prioritizes_complete_procedure_evidence():
    candidates = [
        hit(1, 9, "Le catalogue mentionne un test d’admission.", 0.99),
        hit(2, 10, "Le dossier et l’entretien sont mentionnés. Le test est à confirmer selon la cohorte.", 0.80),
    ]
    result = document_retrieval._select_candidates(
        "Le test d’admission est-il toujours confirmé pour le cycle ingénieur ?", candidates,
    )
    assert [item["chunk_id"] for item in result] == [2, 1]
