# SA-54 · Answers grounded in official documents

SA-54 gives SA-55 a backend function that turns the candidate's question and authorized conversation history into a French answer with sources from [SA-53](sa53-semantic-retrieval.md).

SA-57 routes both chat endpoints through the configured system prompt. The Python guard uses the candidate's recent turns and saved grounding status to keep contextual official requests on the grounded path. Ordinary chat and deterministic clarifications can skip search. The agent supplies an explicit search scope when available and otherwise passes authorized history to the SA-54 resolver. The Qwen tokenizer budgets both stages when available.

Fee excerpts sent to the model normalize French decimal amounts, preserve precision and isolate requested payment schedules. The source text remains intact. The backend checks recognized monetary amounts with currencies and complete dates against the excerpts cited in each sentence. One failed check triggers a retry. A second failure or a partial answer with no references returns insufficient evidence. A reply opening with an uncited French disclaimer about missing evidence also abstains, even when a later sentence cites background information. Give the verified part first. These checks do not validate every natural-language claim.

Tariff claims must carry any currency qualification from the cited excerpt. A tariff comparison must cite a verified amount for each requested category. A reported absolute difference must match the cited annual totals when it is derived from them. If an applicable schedule explicitly records that instalments are inconsistent, the reply cites the warning and leaves the amounts for the finance office to confirm.

## Backend contract

```python
answer_question(conn, question, *, history=(), institution=None,
                program_code=None, document_types=None, resolved_query=None) -> GroundedAnswer
```

Pass authorized conversation history in chronological order using `role` and `content` fields. The result has `status`, `answer`, and `sources`.

| Status | Meaning |
| --- | --- |
| `answered` | The passages support at least part of the answer. |
| `insufficient_evidence` | The passages cannot establish an answer. An unresolved conflict can include the sources that disagree. |
| `clarification_needed` | The candidate needs to clarify a reference before the search can proceed. |

Each source carries its inline reference number, chunk ID, document ID and version, title, and available heading, page range, and URL. Ollama failures and invalid replies, including invalid citation IDs, raise an `AppError`.

## Answer rules

- The resolver proposes a query, any clarification, and the plausible program names. The backend checks those names against the question and the conversation turns provided to the resolver. An explicitly named program takes priority, and a single confirmed program can anchor a follow-up such as *« Et les frais ? »*. If a clarification has multiple confirmed candidates, the backend asks the user to choose among them. If the program is required and no candidate is known, the backend can still ask for it. The official passages provide the evidence for academic claims.
- The service retrieves up to three passages and uses the highest-ranked passages that fit the prompt budget. Ollama runs the structured calls at temperature zero. The answer cites verified facts with inline references such as `[1]` and states missing details in a separate sentence. The backend validates the reference numbers and returns the cited source details.
- The model classifies the evidence as supported, partial, conflicting, or missing. A partial answer gives verified details and identifies missing information. A conflict on a fact the user asked about returns `insufficient_evidence` and requires at least two distinct passage references. The answer gives the conflicting values and explains that the value cannot be confirmed. When evidence is missing, the backend returns the French fallback with no citations.
- The backend supplies the current date in `Africa/Tunis`. The answer identifies a verified date as past or today when applicable. If a start date is given without an established year, the answer preserves that precision. A past start date alone cannot establish registration status.
- An empty retrieval returns a French insufficient-evidence message directly. The [language instructions in the services README](../../backend/app/services/README.md#changing-the-answer-language) give the exact prompt replacement and fallback changes for future support of French, Tunisian dialect, and Arabizi based on the candidate's language.

## Verification

The [unit tests](../../backend/tests/test_grounded_answers.py) cover question resolution, citation validation, handling of missing and conflicting evidence, date context, and provider errors. The original SA-54 verification with the isolated test database and local Ollama returned **14 septembre** for the fictional Data Atlas program, cited the correct document, and identified the fee as unavailable.

The [Ollama regression tests](../../backend/tests/test_grounded_answers_ollama.py) use real `qwen3.5:9b` and fixed synthetic retrieval results. They cover explicit questions after a comparison, clear and ambiguous follow-ups, partial answers, missing evidence, and conflicting dates with an unrelated passage. Run them from `backend/` in PowerShell with Ollama listening at `127.0.0.1:11434`.

```powershell
$env:RUN_SA54_OLLAMA = '1'
uv run --locked python -m pytest -q tests/test_grounded_answers_ollama.py
```

On the SA-55 merge base `04b5e4c`, the original implementation failed the six initial
live scenarios. With the revised French prompts and structured generation settings,
all seven scenarios passed, including the additional ambiguity check with unfamiliar
program names. After translating the system instructions into English, the same seven
scenarios passed with unchanged French fixtures and model settings. The offline backend
suite passed 243 tests and skipped 46 opt-in tests.
The live regression suite isolates SA-54 by supplying synthetic passages in process.

The first full-stack SA-55 run passed 14 of 17 checks. After the backend started confirming
program candidates, the same 17 checks passed with local Ollama, the isolated PostgreSQL
test database, and the React app in Edge. The candidate fee follow-up, partial answer,
and missing-evidence response all reached retrieval and returned the expected status.
The two-program follow-up still requested clarification. The offline backend suite
passed 248 tests and skipped 46. Synthetic records and files were removed.
