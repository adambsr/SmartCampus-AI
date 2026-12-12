# Academic catalogue enrichment maintenance

The catalogue enrichment was deployed successfully on **12 December 2026 at 22:07:12 WAT (21:07:12 UTC)**. One atomic transaction updated **22 existing programmes and 64 descriptive fields**, plus their 22 timestamps. Post-import checks confirmed preserved records and relationships and a second read-only dry run with **zero pending changes and zero conflicts**. See the [deployment and verification record](catalogue-enrichment-deployment.md) for actual results.

This maintenance package retains the reviewed pre-import baseline, portable dataset, guarded importer and tests. It creates no programmes, relationships, schema objects or migrations. This document records the completed authorized deployment; it does not grant permission for another database connection or import.

The baseline is the actual export at `2026-12-12T18:53:21.794987+00:00`, revision `0016_grounded_message_metadata`: 2 institutions, 31 programmes, 31 admission requirements, 116 accepted backgrounds, 20 unconfirmed tariffs, 4 fee rules, 15 pathways, no specializations and 2 demonstration campaigns. Historical documentation describing revision 0008 is dated historical evidence.

Work belongs on `data/catalogue-enrichment`. Migration 0017 remains reserved for Afra's SA-71 curriculum work. Khaled's SA-57/58 corpus, official RAG ingestion, candidate equivalence contracts and curriculum ingestion are outside this package.

## Reviewed data and evidence

The portable manifest is [catalogue_enrichment_2026-12-12.json](../database/enrichment/catalogue_enrichment_2026-12-12.json). Its five original source files are preserved byte for byte under `sources/`; local Git attributes disable their line-ending conversion so their SHA-256 fingerprints survive checkout. They contain catalogue/research data, not executable instructions.

| Source | Bytes | Records | SHA-256 |
|---|---:|---|---|
| Neon export | 71193 | 31 programmes and associated catalogue tables | `d451d9d32fbff09abbf956a19c235d1a23131a80276a32cf4d1672755b8224bb` |
| Discoveries | 1496 | 5 review cases | `5253f14a2dee89e88e49a0ac22d9a424a795ffdbd87dc7928fb813286093a24f` |
| IIT fees | 131500 | 67 annual records, 138 payment plans | `b65f574e0cb936d7176aec47895ca1cfe4277d4f30df44c1a5c9ac426e984676` |
| Prepared passages | 150220 | 109: 34 academic, 5 registration, 70 tuition | `4ddfaf12df8054459c4242d80a76d50cb1d96d280d4fe7afcb381f6bb9f69f8d` |
| Web research | 24678 | 32: 24 existing codes, 8 without codes | `50ed5eee5ee670969c1ec4792bd56306a6c90536659883ed189375c611ec2c47` |

The [complete field review](catalogue-enrichment-review.md) lists the applied before/after values, provenance and held records. The original baseline and dataset remain frozen for reproducibility; offline validation still describes the original 64-field patch rather than querying the current database. Consolidated passages are not independent confirmation of the original catalogue facts they repeat.

The approved publication policy permits undated descriptive claims with an explicit caveat, while holding time-sensitive academic facts and eligibility-changing writes. Every imported description ends with:

> Informations descriptives issues du site officiel, relevées le 12/12/2026, sans année universitaire confirmée. Modules et débouchés indicatifs et non exhaustifs ; ouverture de la cohorte à confirmer.

The patch copies source arrays literally, preserves order and leaves NULL untouched when a source array is empty. It adds 22 descriptions, 21 module arrays, 13 career arrays and 8 programme source URLs. The frontend labels the modules as non-exhaustive examples. API shapes and routes remain unchanged.

Mécatronique's full official page was retrieved during plan review, resolving the attachment's retrieval limitation. Finance d'entreprise receives its generic description only; the finance-digitale option remains held. The IIT procedure retrieved during review explicitly includes dossier, interview and test; retain all three existing steps. Evidence URLs remain in each field patch, and old source URLs remain in the baseline and audit.

## Offline verification

From the repository root, this command uses Python's standard library only, opens no connection and ignores database credentials:

```powershell
python database/scripts/enrich_catalogue.py --offline-check
```

Omitting the mode also selects offline validation. The default dataset path is resolved relative to the script, so invocation does not depend on the working directory. To retain a detailed report, supply a new stem in an existing directory:

```powershell
python database/scripts/enrich_catalogue.py --offline-check --report D:\SmartCampus\catalogue-offline-review
```

This creates `.json` and `.md` reports and refuses to overwrite existing files. An offline plan digest describes the exported snapshot, not the current database, and cannot authorize application.

Validation checks original byte fingerprints, duplicate JSON keys, non-finite numbers, source-path containment, unique programme mappings, exact field values, provenance, counts, duplicate IDs/natural keys and foreign-key relationships. The allowed write fields are only `description`, `key_modules`, `career_outcomes` and `source_url`. Review-only material cannot generate SQL.

## Separately authorized database dry run

Do not run this step until the owner explicitly authorizes reading the default Neon database. The CLI reads the process environment's `DATABASE_URL` only; it never loads `.env` or uses `TEST_DATABASE_URL`. Supply the credential privately through the process environment. Do not paste or log it.

```powershell
uv run --no-project --with-requirements database/requirements.txt python database/scripts/enrich_catalogue.py --dry-run --authorize-database-read --report D:\SmartCampus\catalogue-neon-review
```

The CLI requires an explicit single Neon hostname, database `neondb` and user. It refuses inherited `PG*` overrides, indirect services, host-address overrides and custom connection options. Search path is pinned to `public`. It reports only a digest of host/port/database/user, never the connection string or password.

Schema pinning uses transaction-local `set_config` after the transaction mode is set. It is not sent as a connection startup option: Neon pooled endpoints reject `search_path` in startup options. This compatibility correction changes no dataset values, approval-digest inputs or database endpoint.

Hostname and database-name checks do not establish which Neon branch owns an endpoint. Before authorizing access, the owner must privately verify that `DATABASE_URL` identifies the approved default branch. The approval's target digest then binds application to that same endpoint and user.

The dry run uses a repeatable-read, read-only transaction. It compares every exported column in all nine catalogue tables plus the Alembic revision, not only edited fields. It reports additions, missing rows, timestamps, field changes and conflicts. Unreviewed catalogue changes or revision 0017 block application pending a newly reviewed baseline; the importer never upgrades or stamps a revision.

## Separately authorized application

Implementation approval does not authorize this step. After reviewing the current database dry run, record explicit write authorization in a private JSON file with exactly these fields:

```json
{
  "plan_sha256": "<copy from the approved database dry-run JSON>",
  "dataset_sha256": "<copy from the same report>",
  "observed_snapshot_sha256": "<copy from the same report>",
  "target_sha256": "<copy from the same report>",
  "approved_by": "<actual approving person>",
  "approval_reference": "<actual authorization reference>",
  "approved_at": "<actual ISO-8601 timestamp with timezone>",
  "expires_at": "<agreed expiry with timezone>",
  "authorize_reads": true,
  "authorize_writes": true
}
```

This is an operator's record of human authorization, not an authentication or digital-signature system. Do not fabricate approval or treat knowing the digest as permission.

```powershell
uv run --no-project --with-requirements database/requirements.txt python database/scripts/enrich_catalogue.py --apply --approval-file D:\SmartCampus\private-catalogue-approval.json --report D:\SmartCampus\catalogue-neon-application
```

The approval must be current and match the exact dataset, target and newly observed plan. Application uses one serializable transaction with five-second lock and thirty-second statement timeouts. It briefly locks the nine catalogue tables against writers, then locks target rows by ascending ID. These locks prevent concurrent catalogue inserts and changes to unversioned child rows while checks and writes run. Candidate readers continue; conflicting writers may briefly wait.

Each UPDATE is fixed SQL with bound values and ID/code/institution/timestamp/content preconditions. It never executes identifiers or SQL from the dataset. All postconditions are checked before commit. A missing record, partial patch, protected-field change, timeout, unexpected affected-row count or SQL failure aborts the whole transaction. There is no `--force` option.

An exact baseline row is pending. A complete desired row with every protected field preserved is already desired and receives no UPDATE, even if its timestamp is newer. A pending row with a changed timestamp is a conflict. After successful application, another dry run shows zero pending changes; a separately approved repeat application performs zero updates and leaves timestamps unchanged.

The script contains no catalogue INSERT, DELETE, TRUNCATE, reset, reseed or schema/migration operation. It never imports `seed_demo.py` or application startup code.

## Audit and recovery

Reports include a run ID, UTC timestamps, source/dataset/plan fingerprints, revision, target digest, field-level differences, conflicts, approval attribution and transaction outcome. Both report files are reserved before a database connection; the intended changes are flushed to disk before the first UPDATE. Each subsequent version is flushed to a temporary file and atomically replaces the owned report file. The JSON is the authoritative machine-readable report; a failure between the two replacements can leave the readable copy behind it.

Exit code 0 means `offline_validated`, `dry_run` or `committed`; other outcomes return 2. `blocked` means a validation/precondition refused the operation; `rolled_back` means an execution failure occurred before commit was attempted. `unknown_commit_outcome` means commit acknowledgement was lost. `committed_audit_failed` means commit returned successfully but final audit publication failed. Never infer rollback from a missing final report or a durable `commit_pending` record.

For an uncertain outcome, stop write retries. After read authorization, obtain a new dry run and compare the observed fields and timestamps with the durable report. Already-desired rows are a no-op. Any other state requires review. Confirm a database recovery point before authorized writes. A later correction uses a separately reviewed inverse patch with current-value preconditions; restoring an old snapshot over subsequent work is not an automatic recovery action provided by this importer.

After authorized application, verify the exact 64-field diff and 22 changed rows, unchanged IDs and relationships, representative catalogue pages and unchanged admissions/eligibility/tariffs/campaigns. Confirm a zero-pending repeat dry run and inspect existing API errors. There is no migration or application API rollout.

## Tests

Importer unit tests run without application startup or a database:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q database/tests/test_catalogue_enrichment.py database/tests/test_catalogue_enrichment_db.py
```

The PostgreSQL tests remain skipped unless both `SMARTCAMPUS_RUN_LOCAL_CATALOGUE_TESTS=1` and `SMARTCAMPUS_LOCAL_CATALOGUE_TEST_URL` are explicitly set after approval. The URL must identify `127.0.0.1` or `::1`, port, user and a disposable database other than `neondb` or either prohibited test-database spelling. The fixture owns only a random `catalogue_test_*` schema and cleans it up after tests. It installs historical catalogue SQL and snapshot rows directly, without the demo seed. Its revision marker represents the fixture baseline; it does not claim to migrate the full application.

Tests cover idempotence, exact patch/source matching, duplicate detection, missing/ambiguous data, newer values/timestamps, protected-table drift, revision drift, approval binding/expiry, parameterization, rollback, concurrent catalogue writers, preserved foreign keys and audit/commit failures. PostgreSQL tests exercise real SQL and locking; offline transaction doubles do not establish those properties on a server.

Backend compatibility tests use the actual existing read routes and candidate helpers against export-backed fake rows, with no settings or network:

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q tests/test_catalogue_enrichment_compatibility.py
```

They cover all 31 programme detail/admission/tariff responses, catalogue counts/search, campaigns, eligibility outcomes, pre-registration guidance and engineering target IDs. Existing pre-registration/equivalence regression suites should also run with dotenv disabled, database environment variables removed and local integration opt-ins disabled. Never run the old database-dependent catalogue tests against shared Neon just because credentials are available.

Initial offline verification (before authorized database verification): the complete database test suite passed 94 tests and skipped 20 database-backed tests. It used the existing cached SQLAlchemy 2.1.9 and Alembic 1.20.1 with bytecode writes disabled, since these separate database tools are absent from the backend environment. The selected backend pre-registration, equivalence, new compatibility and legacy catalogue/admission suites passed 45 tests and skipped 14 database-dependent tests, with dotenv disabled and database credentials removed. Frontend type-checking, original source hashes, the field-review dataset digest and whitespace checks passed.

Authorized deployment prerequisite verification on 12 December 2026 completed all nine PostgreSQL integration tests: **9 passed, 0 failed, 0 skipped** on PostgreSQL 16.16 in an owned disposable Docker container bound only to `127.0.0.1`. Its data was held in container tmpfs, with no host data mount, and the container was removed after the run. The tests confirmed 22 actual programme updates and 64 changed descriptive fields, 22 changed timestamps, preservation of programme IDs/codes/protected fields and non-programme rows, representative business foreign keys, full rollback after a mid-import trigger failure, blocking of a concurrent writer, five drift cases, normalized duplicate detection and a second run with zero updates and unchanged timestamps. The strengthened existing test starts with an intentionally incorrect session schema, verifies transaction-local schema selection and read-only mode, and confirms the caller's schema is restored after dry run, import and repeat import. The run emitted one nonfunctional pytest-cache permission warning; test assertions and JUnit results all passed.

Frontend `npm run lint` and `npm run build` both passed before deployment. Only integration assertions and documentation changed during that prerequisite verification; production importer code and reviewed data remained unchanged. The accepted digest `7a766bc1e92f04516ac5d0fd3283451f12bfaebbc3e6eb5cf76299b85b8b1281` was independently recomputed and matched the final pre-apply dry run. The subsequent explicitly authorized import committed successfully; [the deployment record](catalogue-enrichment-deployment.md) includes its 24 live API checks, rendered frontend checks and zero-change second dry run. Local integration tests inherited no shared-database credentials.

## Repository and operational evidence

Keep the portable manifest, its five fingerprinted source files, importer, tests, frontend module wording and technical documentation under version control. The supplied pre-import catalogue export is a deliberate reproducible baseline fixture containing academic catalogue records; it is not a generated deployment log. Do not replace it with a post-import export or change its source fingerprints.

Keep real connection settings, operator approval files, recovery snapshots and postimages, machine audit logs, JUnit execution artifacts, screenshots and temporary deployment/browser/container helpers outside the repository. The portable deployment record summarizes the verified outcome without endpoint hostnames, database roles, connection strings, target fingerprints or machine-specific artifact paths. A future database operation needs fresh authorization and the importer's live-state checks; the recorded digest is historical evidence of this completed import.

## Held academic changes and future reconciliation

All duration, credits, teaching-language, start-month, label, programme-name, level, active-state and institution values remain unchanged. All 31 admission rows, 116 accepted backgrounds and existing IDs remain unchanged. All specializations, tariffs, fee rules, pathways and campaigns remain unchanged.

The review manifest retains exact admission claims: Prépa and Business Economics bac sections; Droit privé sections with unresolved mapping; LBA English/mathematics results; MBA and Digital Marketing languages/documents; Finance d'entreprise diplomas and selection. IIT engineering document proposals are retained in the registration passages. Do not silently equate `Sciences` with `Sciences expérimentales`. Do not use LBA's graduation GPA as an admission minimum, or programme deadlines as official campaign windows.

The nine entirely held programmes are Industries 4.0, Architecture, Droit, Ingénierie économique et financière, ETL, TL, Comptabilité, Finance and RH. Architecture's six years remain an unverified historical inference; keeping the value does not confirm it. Civil-engineering material dated 2025-2026 is not relabelled 2026-2027. GI's GLID/ARSI/SDIA versions and language variants remain held for cohort confirmation.

Future programme reconciliation must address eight entries without stable codes: Business Intelligence, common management curriculum, Logistique et production, Management, Marketing, professional accounting master, Digital Marketing EN and MSc Finance. Clarify a management parent with six tracks while preserving existing Comptabilité/Finance/RH identities. Also review Droit/Droit privé, ETL/TL, FR/EN variants, Industries 4.0 availability and the five discovery cases. No new codes or migration numbers are allocated here.

Future tariff design needs academic/study year, language variant, special eligibility, registration/tuition/annual breakdowns, payment plans/installments, event deadlines and at least three decimal places using Decimal arithmetic. Preserve source pages, original values and currency certainty. The 67 records comprise 26 explicit EUR and 41 presumed TND records. There are 134 consistent schedules, one amount conflict (22455 EUR of installments versus 2455 EUR tuition), and three civil-engineering schedules with earlier-year dates. Do not silently correct these, infer currency, attach broad fee categories to every speciality or promote the 20 legacy tariffs to confirmed.
