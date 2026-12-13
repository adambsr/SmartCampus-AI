"""SA-53 semantic retrieval over the published document corpus."""

import re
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


_YEARS = ("première", "deuxième", "troisième", "quatrième", "cinquième", "sixième")


def _study_years(text: str) -> set[int]:
    years = set()
    for index, name in enumerate(_YEARS, 1):
        if re.search(rf"\b(?:{name}|{index}(?:re|ère|ere|e|ème|eme))\s+année\b", text, re.I):
            years.add(index)
    return years


def _select_candidates(question: str, candidates: list[dict]) -> list[dict]:
    """Keep tariff rows matching the requested cohort and cover both tracks."""
    years = _study_years(question)
    tracks = [t for t in ("anglophone", "francophone") if t in question.lower()]
    categories = set(re.findall(r"étranger|standard|nau\b", question.lower()))
    plans = set(re.findall(r"mensuel|trimestriel|semestriel", question.lower()))
    selected_plans = []
    selected = []
    for hit in candidates:
        heading = (hit["heading_path"] or "").lower()
        if "frais" in heading:
            row_years = _study_years(heading)
            if years and row_years and not years.intersection(row_years):
                continue
            if categories and row_years and not any(c in heading for c in categories):
                continue
            if tracks and any(t in heading for t in ("anglophone", "francophone")):
                if not any(t in heading for t in tracks):
                    continue
            if plans and any(plan in hit["content"].lower() for plan in plans):
                selected_plans.append(hit)
                continue
        selected.append(hit)
    selected = selected_plans + selected
    if len(tracks) == 2:
        for track in reversed(tracks):
            for i, hit in enumerate(selected):
                if track in (hit["heading_path"] or "").lower():
                    selected.insert(0, selected.pop(i))
                    break
    return selected


def retrieve_passages(
    conn: Connection,
    question: str,
    *,
    institution: str | None = None,
    program_code: str | None = None,
    document_types: Sequence[str] | None = None,
) -> list[RetrievedPassage]:
    """Return up to three ranked passages with their citation metadata."""
    campuses = set(re.findall(r"\b(?:IIT|ISB)\b", question.upper()))
    if institution is None and len(campuses) == 1:
        institution = campuses.pop()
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
    for hit in _select_candidates(question, candidates):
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
