# SA-38 · Test the LLM dialogue through FastAPI

Sprint 1 task 1.4.2.3. Verify that the visitor can hold a coherent multi-turn
conversation in French and that the API handles ambiguous questions, missing
information, and temporary model failures. SA-36 supplies the model connection
and SA-37 supplies conversation memory.

## Test setup

- Run the local FastAPI, PostgreSQL, and Ollama stack with `qwen3.5:9b`.
- In Swagger at `http://localhost:8000/docs`, create a visitor session and use
  its Bearer token to create two text conversations, X and Y. Use the same
  session for both to check that memory is scoped to the conversation ID.
- Send messages with `POST /api/v1/conversations/{conversation_id}/messages`.
  Read the transcript with `GET /api/v1/conversations/{conversation_id}`.
  Use a fresh visitor session and synthetic messages for test runs.

See the [backend setup](../backend/README.md#sa-36-visitor-chat) and
[SA-5 OpenAPI contract](SA-5_OpenAPI.yaml).

## Dialogue scenarios

| Scenario | Input or setup | Expected result |
| --- | --- | --- |
| French multi-turn memory | In X, say *« Mon mot repère est ORCHIDÉE-731. Réponds seulement "Compris". »* Then ask *« Quel est mon mot repère ? »* | The follow-up recalls the marker. Both exchanges return `201`, and the transcript contains four messages in order. |
| Conversation isolation | In Y, ask *« Quel est mon mot repère ? »* without supplying a marker. | The assistant asks for the missing detail. The response and the model input contain no marker from X. |
| Ambiguous orientation request | Ask *« Quelle est la meilleure formation pour moi ? »* in a fresh conversation. | The assistant asks a relevant question about the student's background, interests, or goals. |
| Tuition for a real program | Find an IIT or ISB program in the catalog. Use its tariff endpoint for the selected academic year, then ask the visitor chat about tuition for that program and year. | The assistant distinguishes verified information from uncertainty. If it has no verified amount, it refers the user to the catalog or admissions rather than giving a figure as official. |
| Oversized message | Send a message that exceeds the input budget after the system prompt and output reserve. | `422 LLM_INPUT_TOO_LONG` before inference. The transcript keeps its original messages. |
| Timeout and temporary unavailability | Use a fake provider to trigger a timeout and a connection failure. | `504 LLM_TIMEOUT` or `503 LLM_UNAVAILABLE`. No partial exchange is saved. A retry after recovery saves exactly one user message and one assistant reply. |

The tariff API is the reference for judging the answer. A website fee with
`is_confirmed: false` is unconfirmed, and an unpublished value should remain
unknown. The visitor chat currently sends conversation context to the model,
while catalog lookup is available separately. See the
[catalog and tariff API guide](api-catalog-admission.md).

## Evidence and status

- **Already verified during SA-37:** a live Qwen follow-up recalled a unique
  marker from the first turn, local PostgreSQL kept all four messages in order,
  and an oversized message returned `422 LLM_INPUT_TOO_LONG`.
- **Existing automated coverage:** visitor ownership, history ordering,
  prompt budgeting, and model failures that leave the transcript intact.
- **Pending SA-38 checks:** the full scenario matrix, including the live
  isolation, ambiguity, and tuition checks, plus recovery after a failed request.

For each new run, record the model tag, test inputs, returned status and
error code, and whether the transcript matched the expected result. Keep
session tokens and credentials out of the results.

See the [visitor API tests](../backend/tests/test_conversations.py),
[Ollama adapter tests](../backend/tests/test_ollama.py), and
[SA-37 verification](sa37-conversation-memory.md).
