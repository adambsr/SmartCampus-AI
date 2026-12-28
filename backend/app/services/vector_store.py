"""SA-46: store document passages with their embeddings and search them.

The vectors come from SA-45 (``qwen3-embedding:0.6b``: 1024 dimensions, cosine
similarity). Only chunks of **published** documents, at their **current version**,
are ever returned by ``search_chunks``: drafts, withdrawn documents, archived pages
and older versions stay out of the agent's answers.
"""
import json
import math
from collections.abc import Sequence
from typing import Any

from psycopg import Connection
from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.errors import AppError

EMBEDDING_DIMENSIONS = 1024  # fixed by migration 0013_vector_store


class ChunkToStore(BaseModel):
    """One SA-45 passage with its embedding, ready to be saved."""

    model_config = ConfigDict(extra="forbid")

    chunk_index: int = Field(ge=0)
    content: str = Field(min_length=1)
    heading_path: str | None = None
    token_count: int | None = Field(default=None, ge=0)
    embedding: list[float]
    metadata: dict[str, Any] = Field(default_factory=dict, description="e.g. page_start, page_end")

    @field_validator("embedding")
    @classmethod
    def check_vector(cls, value: list[float]) -> list[float]:
        return validate_vector(value)


def validate_vector(value: Sequence[float]) -> list[float]:
    if len(value) != EMBEDDING_DIMENSIONS:
        raise ValueError(f"embedding must have {EMBEDDING_DIMENSIONS} dimensions, got {len(value)}")
    vector = [float(x) for x in value]
    if not all(math.isfinite(x) for x in vector):
        raise ValueError("embedding contains NaN or infinite values")
    if not any(vector):
        raise ValueError("embedding cannot be all zeros (no cosine direction)")
    return vector


def to_pgvector(vector: Sequence[float]) -> str:
    """pgvector text form, sent as a parameter and cast with ::vector."""
    return "[" + ",".join(repr(float(x)) for x in vector) + "]"


def chunks_with_embeddings(chunks: Sequence[Any], embeddings: Sequence[Sequence[float]], *,
                           document_id: int, document_version: int) -> list[ChunkToStore]:
    """Pair SA-45 ``Chunk`` objects with the vectors ``embed()`` returned, in the same order.

    Refuses a count mismatch and chunks that belong to another document or version.
    """
    if len(chunks) != len(embeddings):
        raise AppError("INVALID_CHUNKS", "One embedding is needed per chunk.", 422)
    if any((c.document_id, c.document_version) != (document_id, document_version) for c in chunks):
        raise AppError("INVALID_CHUNKS", "Every chunk must belong to the stored document version.", 422)
    return [
        ChunkToStore(chunk_index=c.chunk_index, content=c.content, heading_path=c.heading_path,
                     token_count=c.token_count, embedding=list(vector), metadata=dict(c.metadata))
        for c, vector in zip(chunks, embeddings, strict=True)
    ]


def store_document_chunks(
    conn: Connection, *, document_id: int, document_version: int,
    chunks: Sequence[ChunkToStore], embedding_model: str,
) -> int:
    """Replace the chunks of one document version. Running it twice gives the same rows.

    Only the document's current version can be stored, so a slow job cannot write
    passages of a version that has already been replaced.
    """
    indexes = [c.chunk_index for c in chunks]
    if len(indexes) != len(set(indexes)):
        raise AppError("INVALID_CHUNKS", "chunk_index values must be unique.", 422)
    if not embedding_model.strip():
        raise AppError("INVALID_CHUNKS", "embedding_model is required.", 422)
    with conn.transaction():
        row = conn.execute("SELECT version FROM source_document WHERE id = %s FOR UPDATE",
                           (document_id,)).fetchone()
        if row is None:
            raise AppError("DOCUMENT_NOT_FOUND", "The document was not found.", 404)
        if row["version"] != document_version:
            raise AppError("STALE_DOCUMENT_VERSION",
                           f"Version {document_version} is not the current version ({row['version']}).", 409)
        conn.execute("DELETE FROM document_chunk WHERE document_id = %s AND document_version = %s",
                     (document_id, document_version))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO document_chunk (document_id, document_version, chunk_index, heading_path,"
                " content, token_count, embedding, embedding_model, metadata)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s::vector, %s, %s::jsonb)",
                [(document_id, document_version, c.chunk_index, c.heading_path, c.content, c.token_count,
                  to_pgvector(c.embedding), embedding_model, json.dumps(c.metadata, ensure_ascii=False)) for c in chunks],
            )
    return len(chunks)


def search_chunks(
    conn: Connection, query_embedding: Sequence[float], *, limit: int = 5,
    institution: str | None = None, program_code: str | None = None,
    document_types: Sequence[str] | None = None, min_similarity: float | None = None,
    embedding_model: str | None = None,
) -> list[dict[str, Any]]:
    """Nearest passages by cosine similarity, from published current documents only."""
    try:
        query = to_pgvector(validate_vector(query_embedding))
    except ValueError as exc:
        raise AppError("INVALID_QUERY_EMBEDDING", str(exc), 422) from None
    if not 1 <= limit <= 50:
        raise AppError("INVALID_SEARCH_LIMIT", "limit must be between 1 and 50.", 422)
    where = [
        "d.publication_status = 'published'",
        "d.status <> 'archived'",
        "d.agent_retrieval_enabled",
        "c.embedding IS NOT NULL",
    ]
    params: list[Any] = [query]
    if institution:
        where.append("i.code = upper(%s)")
        params.append(institution)
    if program_code:
        where.append("p.code = upper(%s)")
        params.append(program_code)
    if document_types:
        where.append("d.document_type::text = ANY(%s)")
        params.append(list(document_types))
    if embedding_model is not None:
        where.append("c.embedding_model = %s")
        params.append(embedding_model)
    sql = (
        "SELECT c.id AS chunk_id, c.document_id, c.document_version, c.chunk_index, c.heading_path,"
        " c.content, c.token_count, c.metadata, d.external_id, d.title,"
        " d.document_type::text AS document_type, d.source_url, d.language, d.academic_year,"
        " i.code AS institution, p.code AS program_code,"
        " 1 - (c.embedding <=> %s::vector) AS similarity"
        " FROM document_chunk c"
        " JOIN source_document d ON d.id = c.document_id AND d.version = c.document_version"
        " JOIN institution i ON i.id = d.institution_id"
        " LEFT JOIN program p ON p.id = d.program_id"
        " WHERE " + " AND ".join(where) +
        " ORDER BY c.embedding <=> %s::vector LIMIT %s"
    )
    with conn.transaction():
        # The HNSW index filters after its search: look at more candidates than we return.
        conn.execute("SELECT set_config('hnsw.ef_search', %s, true)", (str(max(40, limit * 8)),))
        rows = conn.execute(sql, [*params, query, limit]).fetchall()
    if min_similarity is not None:
        rows = [r for r in rows if r["similarity"] >= min_similarity]
    return rows
