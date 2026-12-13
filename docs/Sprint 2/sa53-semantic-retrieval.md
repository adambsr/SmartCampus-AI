# SA-53 · Semantic retrieval

SA-53 retrieves passages from official documents for [SA-54](sa54-grounded-answers.md). It uses [SA-45 embeddings](sa45-chunking-embeddings.md) and the [SA-46 vector store](sa46-vector-store.md). The [SA-49 indexer](sa49-document-indexing.md) populates the store.

## Backend contract

```python
retrieve_passages(conn, question, *, institution=None, program_code=None,
                  document_types=None) -> list[RetrievedPassage]
```

The service embeds the question with the configured embedding model and ranks passages by cosine similarity. The search considers current versions of published, non-archived documents indexed with that model. Callers can filter by institution, program code, and document types.

The service fetches up to 12 candidates and returns up to three passages. A single explicit IIT or ISB scopes the search unless the caller already set an institution. Tariff headings help exclude unrelated years, student categories and language tracks. Requested payment plans and both tracks in a comparison take priority. Other candidates retain cosine order. Within a document version, it keeps the highest-ranked copy of repeated text after normalizing whitespace. Matching passages from different documents retain their own citations.

Tariff searches with an unresolved cycle and a specified study year, or with multiple requested categories, consider up to 50 vector candidates. The ranker reserves space for matching categories and tracks before returning up to three passages. SA-54 also checks applicable headings from current published tariff documents for unresolved cycle, language track or year independently of similarity ranking. The academic year of a tariff and the graduation cohort for a preferential rate are tracked separately when reading headings and questions.

A result carries the passage text, similarity, chunk ID, document ID and version, title, and available heading, PDF page range, source URL, and academic year. The service returns an empty list when no eligible passages match the filters. Embedding and database errors propagate to the caller. Similarity cutoff evaluation belongs to SA-57/58.

## Verification

The [unit tests](../../backend/tests/test_document_retrieval.py) cover ranking, deduplication, citation metadata, empty results, and service errors. The [end-to-end test](../../backend/tests/test_document_retrieval_e2e.py) uploads a DOCX, publishes and indexes it, replaces its version, and withdraws it. To run it, use the isolated test database and local Ollama, ensure the test database's pending indexing queue is empty, then run from `backend/` in PowerShell.

```powershell
$env:RUN_SA53_E2E = '1'
python -m pytest tests/test_document_retrieval_e2e.py
```

The test rolls back its database transaction and removes its temporary document files.
