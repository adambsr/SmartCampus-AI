# SA-37 · Visitor conversation memory

FastAPI sends the system prompt, recent turns from the authorized visitor
conversation, and the new user message in chronological order. Trimming
applies to each model request. Older messages remain available in the
conversation transcript.

## Context budget

| Setting | Default | Purpose |
| --- | --- | --- |
| `LLM_CONTEXT_TOKENS` | 4096 | Context window requested from Ollama through `num_ctx` |
| `LLM_MAX_OUTPUT_TOKENS` | 512 | Space reserved for generation and the maximum generated tokens |
| `LLM_HISTORY_TURNS` | 8 | Maximum prior turns in the prompt, with 0 disabling prior turns |

The backend estimates the input cost from UTF-8 byte length and allowances for
the chat template. This is a conservative estimate for Qwen and is less exact
than running the model's tokenizer. The backend always keeps the system prompt
and latest user message, then fits recent turns from newest to oldest. Old
visitor messages stored before assistant generation can be included on their
own. Only the configured Markdown file supplies system instructions.

See the [context builder](../backend/app/services/conversation_context.py) and
[backend settings](../backend/.env.example).

## API behavior

- A current message that cannot fit alongside the system prompt and output
  reserve returns `422 LLM_INPUT_TOO_LONG`.
- If another exchange is saved during inference, the request based on the older
  transcript receives `409 CONVERSATION_CHANGED`. The user can retry against
  the updated conversation.
- The visitor route uses the existing PostgreSQL tables and SA-36
  `MessageExchange` response. The candidate continuation route retains its
  SA-29 behavior.

## Manual follow-up check

In the local visitor chat, send *« Pour ce test, mon mot repère est
ORCHIDÉE-731. Réponds uniquement "Compris". »* Then send *« Quel est mon mot
repère ? »*. The second reply should use the fact from the first message.
Open a fresh visitor conversation to check that the same follow-up does not
receive the previous conversation's context.

The local Docker smoke test confirmed that Qwen recalled a unique marker
from the first turn, PostgreSQL retained all four messages in order, and a
4,096-character request returned `422 LLM_INPUT_TOO_LONG`. The frontend build
passed and the backend suite reported 76 passed and 14 database-backed tests
skipped.
