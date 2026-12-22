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
See the [SA-53 retrieval contract](../../../docs/Sprint%202/sa53-semantic-retrieval.md).

From `backend/`, set `RUN_SA53_E2E=1` and run `python -m pytest tests/test_document_retrieval_e2e.py`
to exercise the document lifecycle with real Ollama and an isolated `TEST_DATABASE_URL`.
The test needs an empty pending index queue and rolls back its database transaction.

## SA-54 grounded answers

SA-55 calls `grounded_answers.answer_question(conn, question, *, history=(), institution=None,
program_code=None, document_types=None)`. Pass the authorized conversation history in
chronological order with `role` and `content` fields. The result contains `status`, `answer`,
and `sources`. Status is `answered`, `insufficient_evidence`, or `clarification_needed`.
Sources correspond to the inline reference numbers in the answer. An unresolved conflict
can return `insufficient_evidence` with both sources. Provider failures and invalid replies
raise an `AppError`.
See the [SA-54 answer contract and rules](../../../docs/Sprint%202/sa54-grounded-answers.md).

### Changing the answer language

In `backend/app/services/grounded_answers.py`, replace `LANGUAGE_INSTRUCTION`.
The v1 text is:

> Write all user-facing text in French, including clarification questions and statements about missing information.

Use this replacement to match the candidate's latest question:

> Write in the language of the candidate's latest question, including French, Tunisian Arabic, or Arabizi. Preserve official names, amounts, dates, and source references.

Use the original candidate question to choose the response language. Both model calls
receive it alongside any rewritten query used during answer generation. Localize the
backend-generated `NO_EVIDENCE_ANSWER` and `CONFLICT_ANSWER_PREFIX` using the same
language choice. Update the language assertions in
`backend/tests/test_grounded_answers.py` for direct answers, follow-ups,
clarification questions, and the zero-passage fallback.

## SA-71 subject matching

SA-72 calls `equivalence_matching.compare(conn, request, thresholds=None)` with the SA-70
`EquivalenceInput` (optional `target_year`, `target_track`) and stores the returned `EquivalenceResult`,
whose `scope` records the year, track and exact study plan source used. Target subjects come
only from the programme's verified official plan (`study_plans`, loaded from `database/curricula/`
with `scripts.load_study_plans`). Without a verified plan the result is `insufficient_evidence`.
See the [SA-71 method and data](../../../docs/Sprint%202/sa71-correspondance-matieres.md).

## SA-65/66 agent tools

`catalog_tools.TOOLS` lists the read-only catalogue and orientation tools for the SA-62 loop
(`tool.json_schema()` gives the function definition); `catalog_tools.run_tool(conn, name, arguments)`
validates the arguments and returns a `ToolResult` (`status`, French `message`, `data`, `sources`,
`questions`). `orientation.recommend` applies the SA-66 admission and interest rules and asks
questions when the profile is incomplete. Campaign dates are not exposed.
See [SA-65/66 tools](../../../docs/Sprint%202/sa65-sa66-outils-catalogue-orientation.md).

## SA-63 agent action security

`agent_security.dispatch` is the shared tool-policy boundary. Private tools receive verified actor context. A protected registration prepares a `PreparedAction`; `agent_actions` persists and resolves it under the candidate, session, conversation and confirmation locks. Production has no registered private business adapters before SA-76. See the [SA-63 security and handoff contract](../../../docs/Sprint%202/sa63-agent-security.md).

