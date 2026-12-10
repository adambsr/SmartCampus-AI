"""SA-49: keep the vector store in line with the official documents, automatically.

Every relevant document change (SA-48) queues a job in ``document_index_job``. A worker
(``scripts/run_indexer.py``) takes pending jobs and *synchronises* the document: whatever
the change was, it looks at the document as it is now.

- published, not archived: extract (SA-44), chunk and embed (SA-45), store (SA-46),
  then drop passages of older versions;
- otherwise (draft, withdrawn, archived, deleted): remove all its passages.

Because a job always applies the current state, it is idempotent: running it twice, or
running an older job after a newer one, gives the same passages without duplicates.
Pending jobs of the same document are taken together and processed once.
"""
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from psycopg import Connection

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.services.document_chunking import chunk_document
from app.services.document_extraction import ExtractionResult, Section, TableBlock, TextBlock, extract_text
from app.services.document_storage import LocalDocumentStorage
from app.services.embeddings import embed
from app.services.vector_store import chunks_with_embeddings, store_document_chunks

UNUSABLE_EXTRACTIONS = {"needs_ocr", "unreadable"}
# SA-50: failures that may succeed on their own later (Ollama down, slow, network...).
TRANSIENT_ERRORS = ("EMBEDDING_UNAVAILABLE", "EMBEDDING_TIMEOUT", "EMBEDDING_INVALID_RESPONSE",
                    "UNEXPECTED_ERROR")


class IndexingError(Exception):
    """The document cannot be indexed now; the job is marked failed with this code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class Pipeline:
    """The SA-44/45 steps; tests replace them with local stand-ins."""

    extract: Callable[[Path], ExtractionResult] = extract_text
    chunk: Callable[..., list[Any]] = chunk_document
    embed: Callable[[Sequence[str]], list[list[float]]] = embed
    settings: Settings = field(default_factory=get_settings)

    @property
    def storage(self) -> LocalDocumentStorage:
        return LocalDocumentStorage(self.settings.document_storage_dir,
                                    self.settings.document_max_upload_mb * 1024 * 1024)


@dataclass
class SyncResult:
    result: str  # indexed | removed | superseded
    chunks_stored: int = 0
    extraction_status: str | None = None


# Markdown (crawled web pages) ------------------------------------------------------

_HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
_TABLE_RULE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")


def _cells(line: str) -> tuple[str, ...]:
    return tuple(cell.strip() for cell in line.strip().strip("|").split("|"))


def markdown_extraction(markdown: str) -> ExtractionResult:
    """Turn the crawler's Markdown into the SA-44 structure (headings, paragraphs, tables)."""
    sections: list[Section] = []
    stack: list[tuple[int, str]] = []  # open headings: (level, title)
    blocks: list[TextBlock | TableBlock] = []
    paragraph: list[str] = []
    table: list[str] = []

    def flush_paragraph() -> None:
        if paragraph:
            blocks.append(TextBlock(" ".join(paragraph)))
            paragraph.clear()

    def flush_table() -> None:
        if table:
            has_header = len(table) > 1 and _TABLE_RULE.match(table[1].strip())
            rows = [_cells(row) for i, row in enumerate(table) if not (has_header and i == 1)]
            blocks.append(TableBlock(tuple(rows), None, 1 if has_header else 0))
            table.clear()

    def flush_section() -> None:
        flush_paragraph()
        flush_table()
        if blocks:
            sections.append(Section(tuple(title for _, title in stack), tuple(blocks)))
            blocks.clear()

    for raw in markdown.splitlines():
        line = raw.strip()
        heading = _HEADING.match(line)
        if heading:
            flush_section()
            level = len(heading.group(1))
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, heading.group(2)))
        elif line.startswith("|"):
            flush_paragraph()
            table.append(line)
        elif not line:
            flush_paragraph()
            flush_table()
        else:
            flush_table()
            paragraph.append(line)
    flush_section()
    return ExtractionResult(markdown.strip(), tuple(sections), "complete" if sections else "unreadable")


# One document -----------------------------------------------------------------------

def _remove_all(conn: Connection, document_id: int) -> None:
    conn.execute("DELETE FROM document_chunk WHERE document_id = %s", (document_id,))


def _source(conn: Connection, doc: dict[str, Any], pipeline: Pipeline) -> ExtractionResult:
    file = conn.execute(
        "SELECT storage_key FROM source_document_file WHERE document_id = %s AND version = %s",
        (doc["id"], doc["version"]),
    ).fetchone()
    if file:
        try:
            path = pipeline.storage.path(file["storage_key"])
        except AppError:
            path = None
        if path is None or not path.is_file():
            raise IndexingError("FILE_MISSING", "The stored file of the current version was not found.")
        return pipeline.extract(path)
    if doc["content"] and doc["content"].strip():
        return markdown_extraction(doc["content"])
    raise IndexingError("NO_CONTENT", "The document has no file and no extracted text.")


def sync_document(conn: Connection, document_id: int, pipeline: Pipeline) -> SyncResult:
    """Bring one document's passages in line with its current state (idempotent)."""
    doc = conn.execute(
        "SELECT id, version, publication_status::text AS publication_status, status::text AS status, content"
        " FROM source_document WHERE id = %s",
        (document_id,),
    ).fetchone()
    if doc is None or doc["publication_status"] != "published" or doc["status"] == "archived":
        with conn.transaction():
            _remove_all(conn, document_id)
        return SyncResult("removed")

    extracted = _source(conn, doc, pipeline)
    if extracted.status in UNUSABLE_EXTRACTIONS:
        with conn.transaction():
            _remove_all(conn, document_id)  # never keep passages of a file we can no longer read
        raise IndexingError(extracted.status.upper(), f"Text extraction result: {extracted.status}.")

    chunks = pipeline.chunk(extracted, document_id=document_id, version=doc["version"])
    if not chunks:
        raise IndexingError("NO_PASSAGES", "The extracted text produced no passages.")
    vectors = pipeline.embed([c.content for c in chunks])  # slow: outside any transaction
    to_store = chunks_with_embeddings(chunks, vectors, document_id=document_id,
                                      document_version=doc["version"])
    try:
        stored = store_document_chunks(conn, document_id=document_id, document_version=doc["version"],
                                       chunks=to_store, embedding_model=pipeline.settings.embedding_model)
    except AppError as error:
        if error.code in ("STALE_DOCUMENT_VERSION", "DOCUMENT_NOT_FOUND"):
            return SyncResult("superseded")  # changed meanwhile: its own newer job handles it
        raise
    with conn.transaction():
        conn.execute("DELETE FROM document_chunk WHERE document_id = %s AND document_version <> %s",
                     (document_id, doc["version"]))
    return SyncResult("indexed", stored, extracted.status)


# Job queue --------------------------------------------------------------------------

def claim_next(conn: Connection) -> tuple[int, list[int]] | None:
    """Take the oldest pending job and every other pending job of the same document."""
    with conn.transaction():
        first = conn.execute(
            "SELECT id, document_id FROM document_index_job WHERE status = 'pending'"
            " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED"
        ).fetchone()
        if first is None:
            return None
        rows = conn.execute(
            "UPDATE document_index_job SET status = 'running', attempts = attempts + 1, started_at = now(),"
            " finished_at = NULL, error_code = NULL, error_message = NULL"
            " WHERE id IN (SELECT id FROM document_index_job WHERE document_id = %s AND status = 'pending'"
            "              FOR UPDATE SKIP LOCKED)"
            " RETURNING id",
            (first["document_id"],),
        ).fetchall()
    return first["document_id"], sorted(r["id"] for r in rows)


def _finish(conn: Connection, job_ids: list[int], **values: Any) -> None:
    sets = ", ".join(f"{name} = %s" for name in values)
    with conn.transaction():
        conn.execute(f"UPDATE document_index_job SET {sets}, finished_at = now() WHERE id = ANY(%s)",
                     (*values.values(), job_ids))


def run_next(conn: Connection, pipeline: Pipeline) -> dict[str, Any] | None:
    """Process one document's pending jobs. Returns a summary, or None when the queue is empty."""
    claimed = claim_next(conn)
    if claimed is None:
        return None
    document_id, job_ids = claimed
    try:
        outcome = sync_document(conn, document_id, pipeline)
    except IndexingError as error:
        _finish(conn, job_ids, status="failed", error_code=error.code, error_message=error.message[:500])
        return {"document_id": document_id, "jobs": job_ids, "status": "failed", "error_code": error.code}
    except AppError as error:  # embedding service down, invalid chunks...
        _finish(conn, job_ids, status="failed", error_code=error.code, error_message=error.message[:500])
        return {"document_id": document_id, "jobs": job_ids, "status": "failed", "error_code": error.code}
    except Exception as error:  # noqa: BLE001 - a job must never stay 'running' forever
        _finish(conn, job_ids, status="failed", error_code="UNEXPECTED_ERROR",
                error_message=type(error).__name__)
        return {"document_id": document_id, "jobs": job_ids, "status": "failed",
                "error_code": "UNEXPECTED_ERROR"}
    _finish(conn, job_ids, status="done", result=outcome.result, chunks_stored=outcome.chunks_stored)
    return {"document_id": document_id, "jobs": job_ids, "status": "done", "result": outcome.result,
            "chunks_stored": outcome.chunks_stored}


def run_pending(conn: Connection, pipeline: Pipeline, *, max_documents: int = 100) -> list[dict[str, Any]]:
    """Process pending jobs until the queue is empty or ``max_documents`` were handled."""
    summaries = []
    for _ in range(max_documents):
        summary = run_next(conn, pipeline)
        if summary is None:
            break
        summaries.append(summary)
    return summaries


# SA-50: retries and stuck jobs -------------------------------------------------------

def retry_failed(conn: Connection, *, document_id: int | None = None, transient_only: bool = False,
                 max_attempts: int | None = None) -> list[int]:
    """Put failed jobs back in the queue. Returns their ids.

    A failure that a later successful job of the same document already made obsolete is
    not retried. Retrying cannot create duplicates: the worker processes all pending jobs
    of a document once and replaces that document version's passages.
    """
    conditions = ["j.status = 'failed'", "NOT EXISTS (SELECT 1 FROM document_index_job later"
                  " WHERE later.document_id = j.document_id AND later.id > j.id AND later.status = 'done')"]
    params: list[Any] = []
    if document_id is not None:
        conditions.append("j.document_id = %s")
        params.append(document_id)
    if transient_only:
        conditions.append("j.error_code = ANY(%s)")
        params.append(list(TRANSIENT_ERRORS))
    if max_attempts is not None:
        conditions.append("j.attempts < %s")
        params.append(max_attempts)
    with conn.transaction():
        rows = conn.execute(
            "UPDATE document_index_job j SET status = 'pending', started_at = NULL, finished_at = NULL"
            f" WHERE {' AND '.join(conditions)} RETURNING j.id",
            params,
        ).fetchall()
    return sorted(r["id"] for r in rows)


def requeue_stale(conn: Connection, *, older_than_minutes: float = 30) -> list[int]:
    """Jobs left 'running' by a worker that stopped (crash, PC turned off) go back to the queue."""
    with conn.transaction():
        rows = conn.execute(
            "UPDATE document_index_job SET status = 'pending', started_at = NULL"
            " WHERE status = 'running' AND started_at < now() - make_interval(secs => %s) RETURNING id",
            (older_than_minutes * 60,),
        ).fetchall()
    return sorted(r["id"] for r in rows)


def retry_document(conn: Connection, document_id: int) -> dict[str, Any]:
    """Admin action: retry the failed indexing of one document."""
    if not conn.execute("SELECT 1 FROM document_change WHERE document_id = %s LIMIT 1",
                        (document_id,)).fetchone():
        raise AppError("DOCUMENT_NOT_FOUND", "The document was not found.", 404)
    retried = retry_failed(conn, document_id=document_id)
    if not retried:
        raise AppError("NO_FAILED_INDEX_JOB", "This document has no failed indexing job to retry.", 409)
    return {"document_id": document_id, "retried_job_ids": retried}


def list_jobs(conn: Connection, document_id: int, *, limit: int = 20) -> dict[str, Any]:
    """SA-49 follow-up: the latest indexing jobs of a document, newest first."""
    rows = conn.execute(
        "SELECT j.id, j.change_id, c.change_type::text AS change_type, j.action, j.status::text AS status,"
        " j.attempts, j.result, j.chunks_stored, j.error_code, j.error_message, j.created_at,"
        " j.started_at, j.finished_at"
        " FROM document_index_job j JOIN document_change c ON c.id = j.change_id"
        " WHERE j.document_id = %s ORDER BY j.id DESC LIMIT %s",
        (document_id, limit),
    ).fetchall()
    exists = rows or conn.execute("SELECT 1 FROM document_change WHERE document_id = %s LIMIT 1",
                                  (document_id,)).fetchone()
    if not exists:
        raise AppError("DOCUMENT_NOT_FOUND", "The document was not found.", 404)
    passages = conn.execute("SELECT count(*) AS n FROM document_chunk WHERE document_id = %s",
                            (document_id,)).fetchone()["n"]
    return {"document_id": document_id, "indexed_passages": passages, "items": rows}
