"""SA-46 vector store tests.

The first tests need no database. The search tests run only when
DOCUMENTS_TEST_DATABASE_URL points to a local throwaway PostgreSQL with pgvector,
migrated to head (see test_admin_documents_db.py). Never point it at Neon.
"""
import math
import os
from uuid import uuid4

import psycopg
import pytest
from psycopg.rows import dict_row
from pydantic import ValidationError

from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import WhitespaceSplit

from app.core.config import Settings
from app.core.errors import AppError
from app.services import document_chunking
from app.services.document_chunking import chunk_document
from app.services.document_extraction import ExtractionResult, Section, TableBlock, TextBlock
from app.services.vector_store import (
    EMBEDDING_DIMENSIONS, ChunkToStore, chunks_with_embeddings, search_chunks, store_document_chunks,
    to_pgvector,
)

DB_URL = os.environ.get("DOCUMENTS_TEST_DATABASE_URL")
needs_db = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")
MODEL = "qwen3-embedding:0.6b"


def axis(i: int, noise: float = 0.0) -> list[float]:
    """A unit-like vector pointing along axis i: chunks on the same axis are similar."""
    vector = [noise] * EMBEDDING_DIMENSIONS
    vector[i] = 1.0
    return vector


def chunk(index: int, direction: int, text: str = "Passage", **extra) -> ChunkToStore:
    return ChunkToStore(chunk_index=index, content=f"{text} {index}", embedding=axis(direction), **extra)


# No database ---------------------------------------------------------------------

@pytest.mark.parametrize("vector", [
    [1.0] * 768, [0.0] * EMBEDDING_DIMENSIONS, [math.nan] + [1.0] * (EMBEDDING_DIMENSIONS - 1),
])
def test_chunk_rejects_bad_vectors(vector) -> None:
    with pytest.raises(ValidationError):
        ChunkToStore(chunk_index=0, content="x", embedding=vector)


def test_chunk_rejects_empty_text_and_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        ChunkToStore(chunk_index=0, content="", embedding=axis(0))
    with pytest.raises(ValidationError):
        ChunkToStore(chunk_index=0, content="x", embedding=axis(0), page=3)


def test_vector_literal() -> None:
    assert to_pgvector([1, 0.5, -2]) == "[1.0,0.5,-2.0]"


def test_duplicate_chunk_indexes_are_refused_before_any_query() -> None:
    with pytest.raises(AppError) as error:
        store_document_chunks(None, document_id=1, document_version=1,  # type: ignore[arg-type]
                              chunks=[chunk(0, 1), chunk(0, 2)], embedding_model=MODEL)
    assert error.value.code == "INVALID_CHUNKS"


def test_search_validates_the_query_vector_before_any_query() -> None:
    with pytest.raises(AppError) as error:
        search_chunks(None, [1.0] * 10)  # type: ignore[arg-type]
    assert error.value.code == "INVALID_QUERY_EMBEDDING"


def test_sa45_settings_match_the_vector_column() -> None:
    settings = Settings(_env_file=None)
    assert settings.embedding_dimensions == EMBEDDING_DIMENSIONS
    assert settings.embedding_model == MODEL


@pytest.fixture
def sa45_chunks(monkeypatch):
    """Real SA-45 chunk_document output, with a small local tokenizer (as in KC's tests)."""
    local = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    local.pre_tokenizer = WhitespaceSplit()
    monkeypatch.setattr(document_chunking, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_chunking, "_get_tokenizer", lambda model, revision: local)

    def make(document_id: int, version: int):
        extracted = ExtractionResult("", (
            Section(("Frais", "Génie Informatique"), (TextBlock("Inscription 800 DT", 1),
                                                      TextBlock("Mensuel 667 DT sur 9 mois", 2))),
            Section(("Calendrier",), (TableBlock((("Étape", "Date"), ("Dépôt", "à confirmer")), 3),)),
            Section((), (TextBlock("Texte sans titre", 4),)),
        ), "complete")
        return chunk_document(extracted, document_id=document_id, version=version)
    return make


def test_sa45_chunks_map_to_stored_chunks(sa45_chunks) -> None:
    chunks = sa45_chunks(7, 2)
    stored = chunks_with_embeddings(chunks, [axis(i) for i in range(len(chunks))],
                                    document_id=7, document_version=2)
    assert [s.chunk_index for s in stored] == [c.chunk_index for c in chunks]
    assert stored[0].heading_path == "Frais > Génie Informatique"
    assert stored[0].metadata == {"page_start": 1, "page_end": 2}
    assert stored[-1].heading_path is None
    assert all(s.content == c.content and s.token_count == c.token_count for s, c in zip(stored, chunks))


def test_sa45_chunks_need_one_vector_each_and_the_same_document(sa45_chunks) -> None:
    chunks = sa45_chunks(7, 2)
    for vectors, doc, version in [([axis(0)], 7, 2), ([axis(0)] * len(chunks), 7, 3),
                                  ([axis(0)] * len(chunks), 8, 2)]:
        with pytest.raises(AppError) as error:
            chunks_with_embeddings(chunks, vectors, document_id=doc, document_version=version)
        assert error.value.code == "INVALID_CHUNKS"


# Throwaway PostgreSQL ------------------------------------------------------------

@pytest.fixture
def db():
    from tests.test_admin_documents_db import _assert_disposable
    _assert_disposable(DB_URL)
    conn = psycopg.connect(DB_URL, row_factory=dict_row)
    tag = uuid4().hex[:6].upper()
    inst = {}
    for code in ("A", "B"):
        inst[code] = conn.execute("INSERT INTO institution (code, name) VALUES (%s, %s) RETURNING id",
                                  (f"{code}{tag}", f"Test {code}")).fetchone()["id"]
    program = conn.execute("INSERT INTO program (institution_id, code, name, level) VALUES (%s, %s, 'P', 'licence')"
                           " RETURNING id", (inst["A"], f"PA-{tag}")).fetchone()["id"]

    def document(title, *, status="published", institution="A", version=1, doc_type="tuition_fees",
                 processing="active", program_id=None):
        return conn.execute(
            "INSERT INTO source_document (external_id, institution_id, program_id, title, document_type, format,"
            " version, publication_status, published_at, withdrawn_at, status)"
            " VALUES (%s, %s, %s, %s, %s::document_type, 'pdf', %s, %s::publication_status,"
            " CASE WHEN %s = 'published' THEN now() END, CASE WHEN %s = 'withdrawn' THEN now() END,"
            " %s::document_status) RETURNING id",
            (f"test-{uuid4().hex[:12]}", inst[institution], program_id, title, doc_type, version, status,
             status, status, processing),
        ).fetchone()["id"]

    conn.commit()
    try:
        yield conn, tag, document, program
    finally:
        conn.rollback()
        conn.execute("DELETE FROM source_document WHERE institution_id = ANY(%s)", (list(inst.values()),))
        conn.execute("DELETE FROM program WHERE id = %s", (program,))
        conn.execute("DELETE FROM institution WHERE id = ANY(%s)", (list(inst.values()),))
        conn.commit()
        conn.close()


def store(conn, document_id, version, chunks):
    count = store_document_chunks(conn, document_id=document_id, document_version=version,
                                  chunks=chunks, embedding_model=MODEL)
    conn.commit()
    return count


@needs_db
def test_search_returns_only_published_current_passages(db) -> None:
    conn, tag, document, program = db
    published = document("Frais IIT 2026-2027", program_id=program)
    draft = document("Brouillon", status="draft")
    withdrawn = document("Ancien règlement", status="withdrawn")
    archived = document("Page supprimée", processing="archived")
    updated = document("Calendrier", version=2)
    for doc in (draft, withdrawn, archived):
        conn.execute("INSERT INTO document_chunk (document_id, document_version, chunk_index, content,"
                     " embedding, embedding_model) VALUES (%s, 1, 0, 'hidden', %s::vector, %s)",
                     (doc, to_pgvector(axis(7)), MODEL))
    # An old version-1 chunk left behind next to the current version 2.
    conn.execute("INSERT INTO document_chunk (document_id, document_version, chunk_index, content,"
                 " embedding, embedding_model) VALUES (%s, 1, 0, 'old version', %s::vector, %s)",
                 (updated, to_pgvector(axis(7)), MODEL))
    conn.commit()
    store(conn, published, 1, [chunk(0, 7, "Génie Informatique 7800 TND", heading_path="Frais > GI",
                                     token_count=12, metadata={"page_start": 3, "page_end": 3}),
                               chunk(1, 9, "Licence")])
    store(conn, updated, 2, [chunk(0, 7, "Calendrier v2")])

    hits = search_chunks(conn, axis(7, noise=0.01), limit=10, institution=f"A{tag}")
    assert [(h["document_id"], h["document_version"]) for h in hits[:2]] in (
        [(published, 1), (updated, 2)], [(updated, 2), (published, 1)])
    assert {h["document_id"] for h in hits} == {published, updated}
    assert all(h["content"] not in ("hidden", "old version") for h in hits)
    top = next(h for h in hits if h["document_id"] == published)
    assert top["similarity"] > 0.9 and top["heading_path"] == "Frais > GI"
    assert top["metadata"] == {"page_start": 3, "page_end": 3} and top["program_code"] == f"PA-{tag}"
    assert hits[-1]["similarity"] < 0.1  # the Licence passage points elsewhere

    assert search_chunks(conn, axis(7), institution=f"B{tag}") == []
    by_program = search_chunks(conn, axis(7), program_code=f"pa-{tag}")
    assert {h["document_id"] for h in by_program} == {published}
    assert search_chunks(conn, axis(7), institution=f"A{tag}", document_types=["regulation"]) == []
    close = search_chunks(conn, axis(7), institution=f"A{tag}", min_similarity=0.5)
    assert all(h["similarity"] >= 0.5 for h in close) and len(close) == 2


@needs_db
def test_storing_twice_replaces_instead_of_duplicating(db) -> None:
    conn, tag, document, _ = db
    doc = document("Règlement")
    assert store(conn, doc, 1, [chunk(0, 1), chunk(1, 2), chunk(2, 3)]) == 3
    assert store(conn, doc, 1, [chunk(0, 1), chunk(1, 2)]) == 2
    rows = conn.execute("SELECT chunk_index, embedding_model FROM document_chunk WHERE document_id = %s"
                        " ORDER BY chunk_index", (doc,)).fetchall()
    assert [r["chunk_index"] for r in rows] == [0, 1] and {r["embedding_model"] for r in rows} == {MODEL}


@needs_db
def test_old_versions_and_unknown_documents_are_refused(db) -> None:
    conn, tag, document, _ = db
    doc = document("Frais", version=3)
    with pytest.raises(AppError) as error:
        store_document_chunks(conn, document_id=doc, document_version=2, chunks=[chunk(0, 1)],
                              embedding_model=MODEL)
    assert error.value.code == "STALE_DOCUMENT_VERSION"
    conn.rollback()
    with pytest.raises(AppError) as error:
        store_document_chunks(conn, document_id=999999999, document_version=1, chunks=[chunk(0, 1)],
                              embedding_model=MODEL)
    assert error.value.status_code == 404
    conn.rollback()


@needs_db
def test_database_enforces_the_vector_size(db) -> None:
    conn, tag, document, _ = db
    doc = document("Frais")
    with pytest.raises(psycopg.errors.DataException):
        conn.execute("INSERT INTO document_chunk (document_id, document_version, chunk_index, content,"
                     " embedding, embedding_model) VALUES (%s, 1, 0, 'x', %s::vector, %s)",
                     (doc, to_pgvector([1.0] * 768), MODEL))
    conn.rollback()
    index = conn.execute("SELECT indexdef FROM pg_indexes WHERE indexname = 'document_chunk_embedding_hnsw_idx'"
                         ).fetchone()["indexdef"]
    assert "hnsw" in index and "vector_cosine_ops" in index


@needs_db
def test_sa45_pipeline_output_is_stored_and_found(db, sa45_chunks) -> None:
    conn, tag, document, _ = db
    doc = document("Frais GI", version=1)
    chunks = sa45_chunks(doc, 1)
    vectors = [axis(10 + i) for i in range(len(chunks))]  # stand-in for embed()
    stored = store_document_chunks(conn, document_id=doc, document_version=1, embedding_model=MODEL,
                                   chunks=chunks_with_embeddings(chunks, vectors, document_id=doc,
                                                                 document_version=1))
    assert stored == len(chunks)
    [top] = search_chunks(conn, axis(10), limit=1, institution=f"a{tag}")
    assert top["document_id"] == doc and top["heading_path"] == "Frais > Génie Informatique"
    assert top["metadata"] == {"page_start": 1, "page_end": 2} and top["similarity"] > 0.99
