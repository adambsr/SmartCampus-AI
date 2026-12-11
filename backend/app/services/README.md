# Business services

Application and business logic live here. Endpoint modules handle HTTP concerns
and call services; settings belong in `app.core`. Implemented services include
catalog and admissions access, SA-25 visitor sessions, SA-26 conversations, and
SA-28 account authentication, roles, candidate reads, and staff account
management. SA-29 adds consented visitor-session conversation linking and
candidate conversation history. SA-36 adds one-turn assistant replies to the
visitor API via the chat model interface and its Ollama adapter.

SA-44 provides local PDF and DOCX extraction through `document_extraction.extract_text`.
See the [extraction contract and handoffs](../../../docs/Sprint%202/sa44-document-extraction.md).

SA-45 adds heading-aware chunking and Qwen3 embeddings. See the
[setup, interfaces, and SA-49 handoff](../../../docs/Sprint%202/sa45-chunking-embeddings.md).

SA-53 exposes `document_retrieval.retrieve_passages(conn, question, *, institution=None,
program_code=None, document_types=None)` for SA-54. It searches published, current documents
indexed with the configured embedding model and returns up to three passages in similarity order.
It keeps the highest-ranked copy of repeated text within a document version, ignoring whitespace
differences, and keeps citations from different documents. Each result includes the passage text,
similarity, chunk ID, document ID and version, title, heading, PDF page range, and source URL when
available. An empty result is `[]`. Embedding and database errors propagate to the caller.

From `backend/`, set `RUN_SA53_E2E=1` and run `python -m pytest tests/test_document_retrieval_e2e.py`
to exercise the document lifecycle with real Ollama and an isolated `TEST_DATABASE_URL`.
The test needs an empty pending index queue and rolls back its database transaction.
