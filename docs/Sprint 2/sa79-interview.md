# SA-79 — Candidate interview delivery

## Scope and ownership

SA-79 provides one resumable interview attempt per candidate-owned application in `interview_scheduled` status. The backend owns question selection, pinned versions, answer validation, and progression. SA-79 presents bank questions only; generated questions and SA-80 evaluation/reporting are out of scope.

The selection defaults are six questions: two beginner, two intermediate, and two advanced. `INTERVIEW_QUESTION_COUNT`, `INTERVIEW_BEGINNER_QUESTION_COUNT`, `INTERVIEW_INTERMEDIATE_QUESTION_COUNT`, and `INTERVIEW_ADVANCED_QUESTION_COUNT` configure the total and quotas. The per-difficulty counts must sum to the total. If a programme lacks the configured eligible questions, start returns `409 QUESTION_BANK_INSUFFICIENT` and creates no attempt.

## Question bank and persistence

Use `app.services.interview_questions.list_questions()` for the programme code derived from the verified application. Fetch all pages; the service default is 50. The question bank currently has no publication or withdrawal field, so all current rows returned for the programme are eligible. Select once, persist the complete ordered question set, and save each exact `(question_id, version)` before returning the first question.

Each turn references `interview_question_version(question_id, version)` with a composite foreign key. One unique attempt per application, unique turn positions, and unique question IDs per attempt protect the session shape. SA-78 revisions append versions; existing turns continue to retrieve their pinned version. Candidate content is always projected with `question.for_candidate()`.

Answers are a discriminated single-choice option ID or free-text value. Validate against the pinned question version. Identical retries are idempotent; conflicting answers and stale turns return 409. The final answer marks the attempt complete without scoring it.

## Candidate API and optional chat read

All routes require an account Bearer token and candidate role:

| Method and path | Behavior |
| --- | --- |
| `POST /api/v1/candidates/me/applications/{application_id}/interview` | Start or resume; return 201 when created and 200 when resumed. |
| `GET /api/v1/candidates/me/applications/{application_id}/interview` | Return progress and the current question only. |
| `POST /api/v1/candidates/me/applications/{application_id}/interview/answers` | Validate the current turn’s answer, save it, and advance. |

Foreign applications return 404. Starting and all turn operations require `interview_scheduled`. Candidate responses use `Cache-Control: private, no-store` and never contain future questions, answer keys, reference answers, or rubrics.

The optional `get_current_interview_question` agent tool is a read-only `ScopedReadTool`. It uses a strict application-ID argument, obtains candidate identity from `ActorContext`, and independently checks attempt ownership. It returns progress and only the current safe question. It is exposed by `business_agent` and invoked through `agent_security.dispatch()`, preserving the model call ID. It cannot start attempts or submit answers. Its registration remains subject to `enabled_tool_names()` and the pending SA-67 policy.

## Migration and tests

Revision `0021_interview_delivery` follows checked-in head `0020_interview_question_bank`. It creates `interview_attempt` and `interview_turn`; apply only after the matching backend is deployed and only through the approved migration workflow. Never target Neon or a shared database in tests.

Offline tests cover request models, safe projections, runtime OpenAPI, and generated migration SQL. Database tests use the existing opt-in disposable loopback PostgreSQL pattern and cover ownership, scheduled eligibility, full pagination, configured quotas, insufficient banks, FK integrity, pinned historical versions, retries, stale turns, concurrency, and tool policy. Frontend tests cover start/resume, sequential answers, progress, completion, and errors at desktop and mobile widths.
