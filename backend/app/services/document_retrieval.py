"""SA-53 semantic retrieval over the published document corpus."""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from psycopg import Connection

from app.core.config import get_settings
from app.services import tariff_scope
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


def applicable_tariff_headings(
    conn: Connection,
    question: str,
    *,
    institution: str | None,
    program_code: str | None,
    document_types: Sequence[str] | None,
) -> list[str]:
    """Check applicable scope in published tariff headings independently of cosine rank."""
    campuses = set(tariff_scope.CAMPUS.findall(question.upper()))
    if institution is None and len(campuses) == 1:
        institution = campuses.pop()
    years = tariff_scope.study_years(question)
    cycles = tariff_scope.cycles(question)
    tracks = set(tariff_scope.TRACK.findall(question.lower()))
    periods = tariff_scope.academic_periods(question)
    if conn is None or institution is None or (years and cycles and tracks and periods):
        return []
    types = list(document_types) if document_types else None
    with conn.transaction():
        rows = conn.execute(
            """SELECT DISTINCT c.heading_path, d.academic_year
               FROM document_chunk c JOIN source_document d
                 ON d.id = c.document_id AND d.version = c.document_version
               JOIN institution i ON i.id = d.institution_id
               LEFT JOIN program p ON p.id = d.program_id
               WHERE d.publication_status = 'published' AND d.status <> 'archived'
                 AND d.agent_retrieval_enabled
                 AND c.embedding IS NOT NULL AND c.embedding_model = %s AND i.code = upper(%s)
                 AND (%s::text IS NULL OR p.code = upper(%s))
                 AND (%s::text[] IS NULL OR d.document_type::text = ANY(%s))
                 AND c.heading_path ILIKE %s""",
            (get_settings().embedding_model, institution, program_code, program_code,
             types, types, "%frais%"),
        ).fetchall()
    categories = tariff_scope.categories(question)
    result = []
    for row in rows:
        heading = row["heading_path"]
        row_periods = tariff_scope.academic_periods(heading)
        row_period = (row_periods[-1] if row_periods else row["academic_year"]) or ""
        if periods and row_period and periods[-1] != row_period.replace("–", "-"):
            continue
        if categories and not categories.intersection(tariff_scope.categories(heading)):
            continue
        row_cycles = tariff_scope.cycles(heading.split(" > ")[-1])
        if cycles and row_cycles and not cycles.intersection(row_cycles):
            continue
        if tracks and not tracks.intersection(tariff_scope.TRACK.findall(heading.lower())):
            continue
        row_years = tariff_scope.study_years(heading)
        if not row_years or (years and not years.intersection(row_years)):
            continue
        if tariff_scope.heading_subject_matches(question, heading):
            result.append(f"{heading} — {row_period}" if row_period and not row_periods else heading)
    return result


def _select_candidates(question: str, candidates: list[dict]) -> list[dict]:
    """Keep tariff rows matching the requested cohort and cover both tracks."""
    years = tariff_scope.study_years(question)
    tracks = [t for t in ("anglophone", "francophone") if t in question.lower()]
    categories = tariff_scope.categories(question)
    cycles = tariff_scope.cycles(question)
    periods = tariff_scope.academic_periods(question)
    period = periods[-1] if periods else None
    tariff_question = tariff_scope.TARIFF.search(question)
    plans = set(re.findall(r"mensuel|trimestriel|semestriel", question.lower()))
    if tariff_scope.INSTALLMENTS.search(question) and re.search(r"\b(?:deux|2)\s+tranches\b", question, re.I):
        plans.add("semestriel")
    selected_plans = []
    selected = []
    scoped_rows = []
    for hit in candidates:
        heading = (hit["heading_path"] or "").lower()
        if "frais" in heading:
            row_years = tariff_scope.study_years(heading)
            row_cycles = tariff_scope.cycles(heading.split(" > ")[-1])
            row_periods = tariff_scope.academic_periods(heading)
            row_period = (row_periods[-1] if row_periods else hit.get("academic_year")) or ""
            if years and row_years and not years.intersection(row_years):
                continue
            if categories and row_years and not categories.intersection(tariff_scope.categories(heading)):
                continue
            if tariff_question and cycles and row_cycles and not cycles.intersection(row_cycles):
                continue
            if tariff_question and period and row_period and period != row_period.replace("–", "-"):
                continue
            if tracks and any(t in heading for t in ("anglophone", "francophone")):
                if not any(t in heading for t in tracks):
                    continue
            if tariff_question and row_years and tariff_scope.heading_subject_matches(question, heading):
                scoped_rows.append(hit)
            if plans and any(plan in hit["content"].lower() for plan in plans):
                selected_plans.append(hit)
                continue
        selected.append(hit)
    selected = selected_plans + selected
    if scoped_rows:
        # Rank the requested programme above other named tariff rows without dropping
        # general sources, such as officially published payment instructions.
        scoped_ids = {hit["chunk_id"] for hit in scoped_rows}
        selected = sorted(selected, key=lambda hit: hit["chunk_id"] not in scoped_ids)
        scoped_rows = [hit for hit in selected if hit["chunk_id"] in scoped_ids]
        coverage = {}
        for hit in scoped_rows:
            heading = hit["heading_path"]
            if len(categories) > 1:
                key = frozenset(tariff_scope.categories(heading) & categories)
            else:
                key = (frozenset(tariff_scope.cycles(heading.split(" > ")[-1])),
                       frozenset(tariff_scope.TRACK.findall(heading.lower())))
            coverage.setdefault(key, hit)
        preferred_ids = {hit["chunk_id"] for hit in coverage.values()}
        selected.sort(key=lambda hit: hit["chunk_id"] not in preferred_ids)
    if len(tracks) == 2:
        for track in reversed(tracks):
            for i, hit in enumerate(selected):
                if track in (hit["heading_path"] or "").lower():
                    selected.insert(0, selected.pop(i))
                    break
    if re.search(r"\btest\b", question, re.I) and re.search(r"\badmission\b", question, re.I):
        selected.sort(key=lambda hit: not all(
            term in hit["content"].lower() for term in ("dossier", "entretien", "test", "cohorte")
        ))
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
        limit=50 if tariff_scope.TARIFF.search(question) and (
            (not tariff_scope.cycles(question) and tariff_scope.study_years(question))
            or len(tariff_scope.categories(question)) > 1
        ) else SEARCH_CANDIDATE_LIMIT,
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
