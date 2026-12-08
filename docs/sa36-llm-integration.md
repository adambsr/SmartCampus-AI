# SA-36 · Connect the LLM to FastAPI

Implemented for the anonymous visitor chat. This is task 1.4.2.1 in Sprint 1,
following the selection of Qwen 3.5 9B in US 1.4.1. The visitor API generates
one reply at a time and stores it with the corresponding user message.

## Implementation decisions

| Decision | Implementation |
| --- | --- |
| Keep the chat flow independent of the provider | `ChatModel.generate(messages)` accepts role-tagged messages and returns reply text. FastAPI injects the implementation through `get_chat_model()`. Changing the Ollama model takes a settings change. Adding another provider takes an adapter and wiring at the injection point. |
| Keep prompt text editable | FastAPI reads `app/prompts/system.md` as UTF-8 at startup. Use `LLM_SYSTEM_PROMPT_PATH` to select another file. Restart FastAPI to load edits. The prompt asks the assistant to clarify uncertainty and refer users to official sources for unverified admissions information. |
| Keep inference outside the database transaction | The route verifies visitor ownership before calling the model, then verifies access again before saving. An expired or transferred session cannot save the exchange. Both messages are written in one transaction using the existing SA-26 schema. |
| Keep provider settings server-side | Ollama configuration lives in backend settings. The defaults are `qwen3.5:9b`, a 120-second response timeout, and 512 output tokens. Use the backend environment to supply any provider credentials. |

See the [chat interface](../backend/app/services/chat_model.py),
[Ollama adapter](../backend/app/services/ollama.py), and
[system prompt](../backend/app/prompts/system.md).

## API contract

`POST /api/v1/conversations/{conversation_id}/messages` takes a visitor
Bearer token and a text message. On success it returns `201 Created` with
`user_message` and `assistant_message`. The same two messages appear in the
conversation history. Model failures leave the transcript as it was.

| HTTP status | Error code |
| --- | --- |
| 502 | `LLM_INVALID_RESPONSE` |
| 503 | `LLM_UNAVAILABLE` |
| 504 | `LLM_TIMEOUT` |

See the [SA-5 OpenAPI contract](SA-5_OpenAPI.yaml) and the
[backend setup and smoke test](../backend/README.md#sa-36-visitor-chat).

## Verification

The local Docker smoke test sent a French question through the frontend proxy
to FastAPI and Ollama. The reply was returned and both messages were retrieved
in order from local PostgreSQL. The frontend build passed. The backend suite
reported 72 passed and 14 database-backed tests skipped. See the
[adapter tests](../backend/tests/test_ollama.py) and
[visitor API tests](../backend/tests/test_conversations.py).

## Handoff for SA-37 and SA-38

- SA-37 starts where the visitor route assembles the two messages for
  `ChatModel.generate()`. It currently sends the Markdown system prompt and
  the latest user message. Reuse SA-26 history to add recent turns from the
  authorized conversation.
- The 512-token limit controls output only. For SA-37, budget the input
  separately, reserve room for the reply, and keep complete recent turns within
  the available space. The runtime context size and token-counting approach
  are implementation decisions for SA-37.
- For SA-38, add a French follow-up whose answer depends on an earlier turn,
  plus ambiguous and unavailable-model cases. The existing SA-36 smoke test
  verifies one real exchange.
- The visitor API currently returns a single JSON response. Streaming is an
  open design decision. Candidate continuation uses the SA-29 text storage
  route. See [SA-29](sa29-guest-account-link.md).
