# smartcampus-backend

SmartCampus AI backend built with FastAPI, Psycopg, PyJWT, and Alembic. It serves the catalog and admissions APIs, visitor sessions and conversations, account authentication, candidate reads, and admin user provisioning.

Sprint 3 adds candidate orientation through SA-66, document indexing summaries, administrator catalogue/payment services, and scoped staff candidate tracking. Deploy migrations `0025_catalogue_management` and `0026_payment_schedules` before this version. The legacy tariff table and programme IDs are preserved. Detailed fees use exact three-decimal money and explicit verification/publication. The guarded import defaults to offline validation and imports official transcriptions only as review drafts. See the [management handoff](../docs/Sprint%203/sa87-sa93-sa94-sa96-sa86-sa97-management-handoff.md) for the exact migration/import commands, permissions, test evidence and real-Ollama acceptance scenarios. These instructions do not authorize changes to a shared database.

Corpus RAG V3 preparation and the test-branch-only document ingestion procedure are in the [Khaled handoff](../docs/Sprint%203/corpus-rag-v3-khaled-handoff.md). The preparation script preserves the original 15 DOCX files, converts seven official IIT Markdown regulations, and verifies the 22-file manifest. The ingestion script uses existing SA-41/42 services, checks the Neon endpoint and revision, and requires a valid admin access token for writes. Neither script publishes documents or runs Ollama.

## Requirements

- Python 3.11 or newer
- [uv](https://docs.astral.sh/uv/)

## Install dependencies

From this directory:

```bash
uv sync
```

To create a local environment file, copy the example and adjust its values:

```powershell
Copy-Item .env.example .env
```

The `.env` file is ignored by Git. Configuration can also be supplied using
environment variables. In addition to `APP_NAME`, `APP_VERSION`,
`API_V1_PREFIX`, `ENVIRONMENT`, `APP_DEBUG`, and `CORS_ORIGINS`, the service needs
`DATABASE_URL`, `VISITOR_SESSION_SECRET`, and a distinct `ACCOUNT_JWT_SECRET`.
Account cookies are Secure by default; `AUTH_COOKIE_SECURE=false` is only for
local HTTP development. Never commit or print secret values.

## Start the development server

```bash
uv run fastapi dev
```

The API is served at http://127.0.0.1:8000. The FastAPI CLI discovers the root
`main.py`, which exposes the single app configured in `app.main`.

## Routes and documentation

- Candidate interview start/resume and current progress: `POST` and `GET /api/v1/candidates/me/applications/{application_id}/interview`.
- Candidate interview answers: `POST /api/v1/candidates/me/applications/{application_id}/interview/answers`.
- `GET /` — preserved FastAPI CLI starter response
- `GET /api/v1/health` — health check
- `/api/v1/institutions` and `/api/v1/programs` — institution list, catalog search, and program detail
- `/api/v1/programs/{code}/admission`, `/eligibility`, and `/tariffs`; `/api/v1/campaigns` — admission information
- `/api/v1/visitor-sessions` and `/api/v1/conversations` — visitor sessions and text conversations
- `/api/v1/auth` — registration, login, refresh, logout, invitation activation, and current account
- `/api/v1/candidates` — candidate profile, application list, and authorized dossier reads
- `/api/v1/visitor-sessions/{session_id}/link` — consented visitor-session transfer to a candidate account
- `/api/v1/candidates/me/conversations` — linked conversation list, read, and continuation
- `/api/v1/admin/users` — admin-only staff provisioning, updates, and invitation issuance
- `/docs` — Swagger UI
- `/redoc` — ReDoc
- `/openapi.json` — OpenAPI schema

API endpoints live under `app/api`; business logic belongs in `app/services`;
shared settings and HTTP behavior live in `app/core`. Expected application errors,
HTTP errors, validation errors, and unexpected server errors use this response
shape:

```json
{
  "error": {
    "code": "NOT_FOUND",
    "message": "Not Found",
    "details": [],
    "request_id": "request-id"
  }
}
```

Every response includes `X-Request-ID`. A caller-provided value is echoed; if it
is absent, the middleware generates a UUID.

The shared `ErrorResponse` schema is also attached to the documented 400, 404,
422, and 500 responses for API routes, so it appears in `/openapi.json` and the
interactive documentation.

## Run tests

```bash
uv run pytest
```

The test suite covers the preserved root route, health check, request IDs, common
error responses, and automatic API documentation.

## Database configuration

The backend connects to the team's Neon PostgreSQL database using `DATABASE_URL`.

When running the backend from the repository root, configure the root `.env` file with the connection string:

```dotenv
DATABASE_URL=postgresql://USER:PASSWORD@HOST/DATABASE?sslmode=require
```

Never commit real database credentials. The `.env` file is ignored by Git.

The backend uses:
- Psycopg 3 for PostgreSQL connections.
- psycopg-pool for connection pooling.

Both dependencies are declared in `pyproject.toml` and locked in `uv.lock`.

Database schema and demo data are managed in the repository's `database/`
directory. Default Neon is at migration
`0008_simplify_roles` (repository head), confirmed by authorized read-only verification on 2026-11-27. The SA-18
seeder truncates application tables and requires `--confirm-reset`; never run it
against the default Neon database or records you need to preserve.

The API includes database-backed program and admission endpoints.


## Project structure

```text
main.py                         FastAPI CLI discovery entry point
app/
  api/v1/                       Versioned routes
  core/                         Settings, request IDs, and error handling
  schemas/                      Shared API schemas
  services/                     Business logic location
  main.py                       App factory and configured FastAPI app
tests/                          Automated tests
pyproject.toml                  Dependencies and pytest configuration
uv.lock                         Locked dependency versions
```

Database integration, migrations, visitor authentication, account authentication,
candidate reads, staff provisioning, and the SA-29 consented guest-conversation
linking flow are implemented. The visitor conversation API generates and stores
assistant replies. Migration
`0007_guest_account_link` is applied to the configured Neon database. Other
database environments must apply it before enabling transfer. See
`../docs/sa29-guest-account-link.md`.

SA-79 uses `INTERVIEW_QUESTION_COUNT` and the three `INTERVIEW_*_QUESTION_COUNT`
settings to select the configured bank mix; defaults are six questions, two per
difficulty. Counts must sum to the total. The candidate service reads all pages
of the SA-78 bank, pins exact question versions on turns, and never sends answer
keys or rubrics in candidate responses. See the
[SA-79 handoff](../docs/Sprint%202/sa79-interview.md).

## SA-36 visitor chat

The [SA-36 handoff](../docs/sa36-llm-integration.md) records the design decisions
and the starting point for SA-37 and SA-38.

### Setup

Run Ollama and install the model configured by `LLM_MODEL` (default
`qwen3.5:9b`). Set `OLLAMA_BASE_URL` to `http://127.0.0.1:11434` when FastAPI
runs on the host, or `http://host.docker.internal:11434` for the local Docker
Desktop stack with Ollama on the host. The `OLLAMA_THINK` setting can request
disabled thinking for the benchmarked Qwen model. Set `OLLAMA_API_KEY` only if
the configured endpoint requires bearer authentication.

The system prompt is [system.md](app/prompts/system.md). To use a different Markdown file,
set `LLM_SYSTEM_PROMPT_PATH` to an absolute path or one relative to the backend's
working directory. FastAPI loads the UTF-8 file at startup and reports missing
or empty prompt files. Restart FastAPI to reload changes. The default Ollama
response timeout is 120 seconds and the default output limit is 512 tokens.
See [.env.example](.env.example) for the setting names.

### Request flow

Visitor and candidate chat use [the agent](app/services/agent.py) with the
configured system prompt and recent authorized turns. Ollama returns a structured
decision. Direct replies have null grounding. Clarifications have no sources.
Search requests go through SA-53 and SA-54 with the original message and the
resolved query. The [Ollama adapter](app/services/ollama.py) validates provider responses.

`POST /api/v1/conversations/{conversation_id}/messages` returns
`201 Created` with a `MessageExchange` containing `user_message` and
`assistant_message`. FastAPI checks the visitor session and conversation
ownership, borrows a connection during inference, then rechecks
access and saves both messages in one transaction. SA-36 uses the existing
conversation tables.

If generation fails, the API saves neither message. It returns a structured
error with code `LLM_INVALID_RESPONSE` (502), `LLM_UNAVAILABLE` (503), or
`LLM_TIMEOUT` (504). See the [SA-5 API contract](../docs/SA-5_OpenAPI.yaml).

The visitor chat returns a single JSON response after generation. SA-37 adds
recent conversation history and an input budget to that request. See the
[SA-37 memory guide](../docs/sa37-conversation-memory.md) for configuration and
how to test a follow-up. Transferred candidate conversations currently accept
and store text messages.

### Verification

Open `http://localhost:5173/chat`, start a visitor conversation, and send
*« J’aime les maths et l’informatique. Quelle question me poserais-tu pour
m’aider à m’orienter ? »*. Check that the assistant replies in French and that
both messages still appear after refreshing the page.

The SA-36 local Docker smoke test used Qwen 3.5 9B and confirmed that both messages
were stored in order and retrievable through the API. The frontend build
passed. The backend suite reported 72 passed and 14 database-backed tests
skipped. The adapter and API tests cover timeout, unavailability, and invalid
replies.

## SA-28 account authentication

SA-28 adds account registration, login, refresh, logout, first-password activation,
role checks, and scoped candidate reads. Account JWTs use `ACCOUNT_JWT_SECRET`,
which must differ from `VISITOR_SESSION_SECRET`. Set it in the deployment environment;
do not use the placeholder from `.env.example`. The additive migration
`0006_account_auth` was applied to the default Neon `DATABASE_URL` on 2026-11-24.

The initial admin password was set privately on the default Neon database on
2026-11-24. The other nine demo accounts remain passwordless. The admin can
issue single-use invitations for those accounts. The one-time
`uv run python -m scripts.bootstrap_admin` command now refuses to run again.
The demo seed truncates data and must not be rerun.

See `../docs/sa28-auth-roles.md` for endpoints, access rules, and deployment notes.

## SA-29 guest conversation transfer

SA-29 adds consented, permanent transfer of an active visitor session's text
conversations to a candidate account. The transfer revokes visitor credentials;
the candidate can read and continue the same conversation IDs and messages after
the visitor session expires. Migration `0007_guest_account_link` was confirmed
applied to the configured Neon database on 2026-11-27. See
`../docs/sa29-guest-account-link.md`.

## Professor actor simplification 2026 11 27

The active roles are candidate, interviewer and admin; Visiteur remains anonymous. Responsable entretiens et rendez-vous and Administrateur are independent actors. Admins can read candidate profiles across IIT/ISB; interviewer reads still require an interview_scheduled application. Private candidate conversations stay candidate-owned. Staff provisioning offers interviewer/admin only, without institution assignment.

Default Neon has 0008_simplify_roles applied after 0007_guest_account_link, confirmed by read-only verification on 2026-11-27. Other environments require their own approved migration application. It disables former academic_staff/direction accounts as interviewers for explicit admin review, preserves account IDs/history and revokes their sessions and unused invitations. Never promote accounts automatically or run the seeder to migrate data. See [SA-17](../docs/sa17-migrations.md) for the approval, recovery and coordinated rollout procedure. Future UML modules are not implemented by this refactor.
