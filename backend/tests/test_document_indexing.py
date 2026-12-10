"""SA-49 automatic indexing.

Markdown tests need no database. The queue tests run on a local throwaway PostgreSQL
migrated to 0015_document_indexing or later (DOCUMENTS_TEST_DATABASE_URL, Neon refused).
They use the real SA-44 extraction and SA-45 chunking (with a small local tokenizer)
and a local stand-in for the Ollama embeddings.
"""
import io
import zlib

import pytest
from docx import Document
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import WhitespaceSplit

from app.core.config import Settings
from app.core.errors import AppError
from app.services import document_chunking
from app.services.document_indexing import Pipeline, markdown_extraction, run_pending
from app.services.document_extraction import TableBlock, TextBlock
from app.services.vector_store import EMBEDDING_DIMENSIONS, search_chunks
from tests.test_admin_documents import PDF, URL
from tests.test_admin_documents_db import DB_URL, env, upload  # noqa: F401

needs_db = pytest.mark.skipif(not DB_URL, reason="DOCUMENTS_TEST_DATABASE_URL not set")


def fake_embed(texts):
    """Bag-of-words vectors: passages sharing words with the query come out similar."""
    vectors = []
    for text in texts:
        vector = [0.0] * EMBEDDING_DIMENSIONS
        for word in text.lower().split():
            vector[zlib.crc32(word.encode()) % EMBEDDING_DIMENSIONS] += 1.0
        vectors.append(vector)
    return vectors


def real_docx(*paragraphs: str) -> bytes:
    document = Document()
    document.add_heading("Frais de scolarité", level=1)
    for text in paragraphs:
        document.add_paragraph(text)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def local_tokenizer(monkeypatch):
    local = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    local.pre_tokenizer = WhitespaceSplit()
    monkeypatch.setattr(document_chunking, "get_settings", lambda: Settings(_env_file=None))
    monkeypatch.setattr(document_chunking, "_get_tokenizer", lambda model, revision: local)


# Markdown from the crawler ------------------------------------------------------------

def test_markdown_keeps_headings_paragraphs_and_tables() -> None:
    result = markdown_extraction(
        "# IIT\nPrésentation\n\n## Frais\n| Programme | Montant |\n|---|---|\n| GI | 667 DT |\n"
        "### Paiement\nEn 9 mois\nsans frais\n## Contact\ncontact@example.com"
    )
    assert result.status == "complete"
    assert [s.heading_path for s in result.sections] == [
        ("IIT",), ("IIT", "Frais"), ("IIT", "Frais", "Paiement"), ("IIT", "Contact")]
    table = result.sections[1].blocks[0]
    assert isinstance(table, TableBlock) and table.header_row_count == 1
    assert table.rows == (("Programme", "Montant"), ("GI", "667 DT"))
    assert result.sections[2].blocks == (TextBlock("En 9 mois sans frais"),)


def test_empty_markdown_is_unreadable() -> None:
    assert markdown_extraction("  \n\n").status == "unreadable"


# Queue on a throwaway database ----------------------------------------------------------

def pipeline_for(storage, embed=fake_embed) -> Pipeline:
    return Pipeline(embed=embed, settings=Settings(_env_file=None, document_storage_dir=storage))


def upload_docx(client, tag, *paragraphs):
    data = {"title": "Frais 2026-2027", "document_type": "tuition_fees", "institution": f"a{tag}"}
    response = client.post(URL, data=data, files={"file": ("frais.docx", real_docx(*paragraphs),
                                                             "application/octet-stream")})
    assert response.status_code == 201, response.text
    return response.json()


def run_for(conn, pipeline, document_id):
    """Run the queue; keep only this test's document (the shared local queue may hold others)."""
    return [s for s in run_pending(conn, pipeline) if s["document_id"] == document_id]


def jobs(client, document_id):
    response = client.get(f"{URL}/{document_id}/index-jobs")
    assert response.status_code == 200, response.text
    return response.json()


@needs_db
def test_publish_indexes_new_version_replaces_withdraw_removes(env) -> None:
    client, conn, tag, _, storage = env
    pipeline = pipeline_for(storage)
    doc = upload_docx(client, tag, "Génie Informatique : 667 DT par mois pendant 9 mois.")
    path = f"{URL}/{doc['id']}"
    assert jobs(client, doc["id"])["items"] == []  # a draft is not indexed

    client.post(f"{path}/publish")
    assert [j["status"] for j in jobs(client, doc["id"])["items"]] == ["pending"]
    [summary] = run_for(conn, pipeline, doc["id"])
    assert summary["status"] == "done" and summary["result"] == "indexed" and summary["chunks_stored"] >= 1
    status = jobs(client, doc["id"])
    assert status["indexed_passages"] == summary["chunks_stored"]
    assert status["items"][0]["status"] == "done" and status["items"][0]["attempts"] == 1
    [hit] = search_chunks(conn, fake_embed(["génie informatique 667 dt"])[0], limit=1, institution=f"a{tag}")
    assert hit["document_id"] == doc["id"] and "667 DT" in hit["content"]
    assert hit["heading_path"] == "Frais de scolarité"

    client.post(f"{path}/versions", files={"file": ("v2.docx", real_docx("Génie Civil : 700 DT par mois."),
                                                    "application/octet-stream")})
    run_for(conn, pipeline, doc["id"])
    versions = conn.execute("SELECT DISTINCT document_version FROM document_chunk WHERE document_id = %s",
                            (doc["id"],)).fetchall()
    assert [v["document_version"] for v in versions] == [2]  # old passages dropped

    client.post(f"{path}/withdraw")
    [summary] = run_for(conn, pipeline, doc["id"])
    assert summary["result"] == "removed"
    status = jobs(client, doc["id"])
    assert status["indexed_passages"] == 0 and status["items"][0]["action"] == "remove"
    assert run_for(conn, pipeline, doc["id"]) == []  # nothing left for this document


@needs_db
def test_pending_jobs_of_one_document_are_processed_once(env) -> None:
    client, conn, tag, _, storage = env
    run_pending(conn, pipeline_for(storage))  # empty the shared local queue first
    doc = upload_docx(client, tag, "Inscription 800 DT.")
    client.post(f"{URL}/{doc['id']}/publish")
    client.post(f"{URL}/{doc['id']}/versions",
                files={"file": ("v2.docx", real_docx("Inscription 850 DT."), "application/octet-stream")})
    calls = []
    summaries = run_for(conn, pipeline_for(storage, embed=lambda t: calls.append(t) or fake_embed(t)), doc["id"])
    assert len(summaries) == 1 and len(summaries[0]["jobs"]) == 2 and len(calls) == 1
    assert {j["status"] for j in jobs(client, doc["id"])["items"]} == {"done"}


@needs_db
def test_unreadable_files_and_embedding_outages_fail_cleanly(env) -> None:
    client, conn, tag, _, storage = env
    pdf = upload(client, tag).json()  # a PDF without any text
    client.post(f"{URL}/{pdf['id']}/publish")
    [summary] = run_for(conn, pipeline_for(storage), pdf["id"])
    assert summary["status"] == "failed" and summary["error_code"] == "UNREADABLE"
    failed = jobs(client, pdf["id"])["items"][0]
    assert failed["status"] == "failed" and failed["error_message"] and failed["finished_at"]

    def outage(texts):
        raise AppError("EMBEDDING_UNAVAILABLE", "The embedding service is unavailable.", 503)
    doc = upload_docx(client, tag, "Bourses d'excellence.")
    client.post(f"{URL}/{doc['id']}/publish")
    [summary] = run_for(conn, pipeline_for(storage, embed=outage), doc["id"])
    assert summary["error_code"] == "EMBEDDING_UNAVAILABLE"
    assert jobs(client, doc["id"])["indexed_passages"] == 0


@needs_db
def test_crawled_markdown_pages_are_indexed_and_deletions_removed(env) -> None:
    client, conn, tag, _, storage = env
    institution = conn.execute("SELECT id FROM institution WHERE code = %s", (f"A{tag}",)).fetchone()["id"]
    doc_id = conn.execute(
        "INSERT INTO source_document (external_id, institution_id, title, document_type, format, source_url,"
        " content, publication_status, published_at)"
        " VALUES (%s, %s, 'Admission', 'registration', 'html', %s, %s, 'published', now()) RETURNING id",
        (f"crawl-{tag}", institution, f"https://example.com/{tag}",
         "# Admission\n## Cycle ingénieur\nDossier, entretien et test écrit."),
    ).fetchone()["id"]
    conn.commit()
    [summary] = run_for(conn, pipeline_for(storage), doc_id)
    assert summary["result"] == "indexed"
    [hit] = search_chunks(conn, fake_embed(["entretien test"])[0], limit=1, institution=f"a{tag}")
    assert hit["heading_path"] == "Admission > Cycle ingénieur"

    conn.execute("DELETE FROM source_document WHERE id = %s", (doc_id,))
    conn.commit()
    [summary] = run_for(conn, pipeline_for(storage), doc_id)
    assert summary["result"] == "removed"
    assert jobs(client, doc_id)["items"][0]["change_type"] == "deleted"


# SA-50: retries, stuck jobs, no duplicates ----------------------------------------------

def outage(texts):
    raise AppError("EMBEDDING_UNAVAILABLE", "The embedding service is unavailable.", 503)


def passages(conn, document_id):
    return conn.execute("SELECT count(*) AS n, count(DISTINCT chunk_index) AS distinct_n FROM document_chunk"
                        " WHERE document_id = %s", (document_id,)).fetchone()


@needs_db
def test_admin_retry_reindexes_once_without_duplicates(env) -> None:
    client, conn, tag, _, storage = env
    doc = upload_docx(client, tag, "Frais d'inscription : 800 DT.")
    client.post(f"{URL}/{doc['id']}/publish")
    [failed] = run_for(conn, pipeline_for(storage, embed=outage), doc["id"])
    assert failed["status"] == "failed"

    retry = client.post(f"{URL}/{doc['id']}/index-jobs/retry")
    assert retry.status_code == 200 and retry.json()["retried_job_ids"] == failed["jobs"]
    assert jobs(client, doc["id"])["items"][0]["status"] == "pending"
    [done] = run_for(conn, pipeline_for(storage), doc["id"])
    assert done["result"] == "indexed"
    latest = jobs(client, doc["id"])["items"][0]
    assert latest["status"] == "done" and latest["attempts"] == 2 and latest["error_code"] is None

    first = passages(conn, doc["id"])
    conn.execute("UPDATE document_index_job SET status = 'pending' WHERE id = %s", (latest["id"],))
    run_for(conn, pipeline_for(storage), doc["id"])  # the same job once more
    assert passages(conn, doc["id"]) == first and first["n"] == first["distinct_n"]

    again = client.post(f"{URL}/{doc['id']}/index-jobs/retry")
    assert again.status_code == 409 and again.json()["error"]["code"] == "NO_FAILED_INDEX_JOB"
    assert client.post(f"{URL}/999999999/index-jobs/retry").status_code == 404


@needs_db
def test_automatic_retry_only_for_temporary_errors_and_limited(env) -> None:
    client, conn, tag, _, storage = env
    from app.services.document_indexing import retry_failed
    pdf = upload(client, tag).json()  # unreadable: an admin must fix the file
    client.post(f"{URL}/{pdf['id']}/publish")
    run_for(conn, pipeline_for(storage), pdf["id"])
    assert retry_failed(conn, document_id=pdf["id"], transient_only=True) == []

    doc = upload_docx(client, tag, "Bourses.")
    client.post(f"{URL}/{doc['id']}/publish")
    for attempt in (1, 2):
        run_for(conn, pipeline_for(storage, embed=outage), doc["id"])
        if attempt == 1:
            assert retry_failed(conn, document_id=doc["id"], transient_only=True, max_attempts=2)
    assert jobs(client, doc["id"])["items"][0]["attempts"] == 2
    assert retry_failed(conn, document_id=doc["id"], transient_only=True, max_attempts=2) == []


@needs_db
def test_stuck_and_obsolete_jobs(env) -> None:
    client, conn, tag, _, storage = env
    from app.services.document_indexing import claim_next, requeue_stale, retry_failed
    run_pending(conn, pipeline_for(storage))  # empty the shared local queue first
    doc = upload_docx(client, tag, "Calendrier.")
    client.post(f"{URL}/{doc['id']}/publish")
    document_id, job_ids = claim_next(conn)  # a worker takes the job, then stops
    assert document_id == doc["id"]
    assert not set(job_ids) & set(requeue_stale(conn, older_than_minutes=30))  # still recent
    conn.execute("UPDATE document_index_job SET started_at = now() - interval '1 hour' WHERE id = ANY(%s)",
                 (job_ids,))
    assert set(job_ids) <= set(requeue_stale(conn, older_than_minutes=30))
    assert run_for(conn, pipeline_for(storage), doc["id"])[0]["result"] == "indexed"

    # A failure followed by a successful newer job is not worth retrying.
    client.post(f"{URL}/{doc['id']}/versions", files={"file": ("v2.docx", real_docx("Calendrier v2."),
                                                                "application/octet-stream")})
    run_for(conn, pipeline_for(storage, embed=outage), doc["id"])
    client.post(f"{URL}/{doc['id']}/versions", files={"file": ("v3.docx", real_docx("Calendrier v3."),
                                                                "application/octet-stream")})
    run_for(conn, pipeline_for(storage), doc["id"])
    assert retry_failed(conn, document_id=doc["id"]) == []
