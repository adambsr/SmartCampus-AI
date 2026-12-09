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
