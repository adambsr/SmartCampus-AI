"""SA-53 semantic retrieval over the published document corpus."""

from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection

from app.core.config import get_settings
from app.services.embeddings import embed
from app.services.vector_store import search_chunks


PASSAGE_LIMIT = 3
SEARCH_CANDIDATE_LIMIT = 12


@dataclass(frozen=True)
class RetrievedPassage:
    chunk_id: int
    content: str
    similarity: float
    document_id: int
    document_version: int
    title: str
    heading_path: str | None
    page_start: int | None
    page_end: int | None
    source_url: str | None
    academic_year: str | None = None


def retrieve_passages(
    conn: Connection,
    question: str,
    *,
    institution: str | None = None,
    program_code: str | None = None,
    document_types: Sequence[str] | None = None,
) -> list[RetrievedPassage]:
    """Return up to three ranked passages with their citation metadata."""
    query_embedding = embed([question.strip()])[0]
    candidates = search_chunks(
        conn,
        query_embedding,
        limit=SEARCH_CANDIDATE_LIMIT,
        institution=institution,
        program_code=program_code,
        document_types=document_types,
        embedding_model=get_settings().embedding_model,
    )

    passages: list[RetrievedPassage] = []
    seen: set[tuple[int, int, str]] = set()
    for hit in candidates:
        key = (hit["document_id"], hit["document_version"], " ".join(hit["content"].split()))
        if key in seen:
            continue
        seen.add(key)
        metadata = hit["metadata"]
        passages.append(RetrievedPassage(
            chunk_id=hit["chunk_id"],
            content=hit["content"],
            similarity=hit["similarity"],
            document_id=hit["document_id"],
            document_version=hit["document_version"],
            title=hit["title"],
            heading_path=hit["heading_path"],
            page_start=metadata.get("page_start"),
            page_end=metadata.get("page_end"),
            source_url=hit["source_url"],
            academic_year=hit.get("academic_year"),
        ))
        if len(passages) == PASSAGE_LIMIT:
            break
    return passages
