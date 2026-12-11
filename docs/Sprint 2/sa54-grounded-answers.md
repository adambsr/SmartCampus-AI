# SA-54 · Answers grounded in official documents

SA-54 gives SA-55 a backend function that turns the candidate's question and authorized conversation history into a French answer with sources from [SA-53](sa53-semantic-retrieval.md).

## Backend contract

```python
answer_question(conn, question, *, history=(), institution=None,
                program_code=None, document_types=None) -> GroundedAnswer
```

Pass authorized conversation history in chronological order using `role` and `content` fields. The result has `status`, `answer`, and `sources`.

| Status | Meaning |
| --- | --- |
| `answered` | The passages support at least part of the answer. |
| `insufficient_evidence` | The passages cannot establish an answer. An unresolved conflict can include the sources that disagree. |
| `clarification_needed` | The candidate needs to clarify a reference before the search can proceed. |

Each source carries its inline reference number, chunk ID, document ID and version, title, and available heading, page range, and URL. Ollama failures and invalid replies, including invalid citation IDs, raise an `AppError`.

## Answer rules

- A clear reference in conversation history can resolve a follow-up such as *« Et les frais ? »*. If several programs are plausible, the service asks which one the candidate means. The official passages provide the evidence for academic claims.
- The service retrieves up to three passages and uses the highest-ranked passages that fit the prompt budget. The answer cites verified details with inline references such as `[1]`. The backend resolves those references against the passages provided to Ollama and returns the cited source details.
- A partial answer gives verified details and identifies missing information. If applicable sources disagree, the answer gives the conflicting values with citations and explains that the value cannot be confirmed.
- The backend supplies the current date in `Africa/Tunis`. The answer identifies a verified date as past or today when applicable. If a start date is given without an established year, the answer preserves that precision. A past start date alone cannot establish registration status.
- An empty retrieval returns a French insufficient-evidence message directly. The [language instructions in the services README](../../backend/app/services/README.md#changing-the-answer-language) give the exact prompt replacement and fallback changes for future support of French, Tunisian dialect, and Arabizi based on the candidate's language.

## Verification

The [unit tests](../../backend/tests/test_grounded_answers.py) cover question resolution, citation validation, handling of missing and conflicting evidence, date context, and provider errors. A read-only check using the isolated test database and real local Ollama returned **14 septembre** for the fictional Data Atlas program, cited the correct test document, and reported that its fee was unavailable.
