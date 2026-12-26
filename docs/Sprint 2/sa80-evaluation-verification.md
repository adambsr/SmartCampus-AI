# SA-80 verification notes

## Automated checks

SA-80 evaluator tests use mocked structured JSON responses. They cover scoring, rubric completeness, score bounds, malformed output, unsupported evidence, unassessable answers, provider failures, exact question-version provenance, queue processing, retries, and report access. They do not require Ollama or model weights.

PostgreSQL integration tests are opt-in and must use only the repository's disposable loopback PostgreSQL setup. They create an isolated random schema and apply the migration chain through `0023_interview_evaluation_append_only`; they must never use Neon or another shared database.

## Deployment prerequisite: live Ollama verification

Before enabling the SA-80 worker in a deployment, an operator must perform a separate smoke test against the deployment's private Ollama service and configured `LLM_MODEL`. Verify that a synthetic completed interview containing free-text and single-choice questions reaches a completed report, that generated criterion evidence quotes the submitted answer, that malformed/timeout responses result in a failed job, and that no request is routed to a public model endpoint. Keep candidate data out of the smoke test.

The live Ollama smoke test is a deployment verification prerequisite, not an automated test requirement. It has not been run as part of this implementation; no model was installed or downloaded.

## Evaluation history

Completed evaluation reports and staff review acknowledgments are append-only at the database level. Completed evaluation updates and deletes, review update/deletes, and truncation are rejected, including when a parent delete would cascade. This preserves history without establishing a retention or account-deletion policy.
