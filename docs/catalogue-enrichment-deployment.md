# Catalogue enrichment deployment of 12 December 2026

The explicitly authorized catalogue enrichment **committed successfully and passed post-import verification** on 12 December 2026 at **22:07:12 WAT (Africa/Lagos), 21:07:12 UTC**. One atomic serializable transaction updated 22 existing programmes, changing 64 descriptive fields and their 22 `updated_at` values. Commit was acknowledged; no retry or uncertain-outcome reconciliation was necessary.

This record summarizes the completed execution. It was finalized from the accepted local reports without another Neon connection. It contains no credentials, endpoint identifiers, database roles, private connection details or reusable write-authorization file.

## Approved scope and actual writes

| Field | Verified changes |
|---|---:|
| `description` | 22 |
| `key_modules` | 21 |
| `career_outcomes` | 13 |
| Programme `source_url` | 8 |
| **Total descriptive fields** | **64** |
| Associated `updated_at` values | 22 |

There were **zero inserts, zero deletions and zero schema changes**. The Alembic revision remained `0016_grounded_message_metadata`. No migration was created, applied, reserved or modified; Afra's reserved 0017 and the SA-71 curriculum contract were untouched. RAG ingestion and SA-57/58 were not changed.

The following stable programme identities were enriched. Field values and source provenance are recorded in the [applied field review](catalogue-enrichment-review.md).

| ID | Programme code | Applied descriptive fields |
|---:|---|---|
| 1 | `IIT-PREPA` | description, key_modules, source_url |
| 2 | `IIT-ING-GI` | description, key_modules, career_outcomes, source_url |
| 3 | `IIT-ING-GC` | description, key_modules, career_outcomes |
| 4 | `IIT-ING-GIND` | description, key_modules, career_outcomes |
| 5 | `IIT-ING-GM` | description, key_modules, career_outcomes |
| 6 | `IIT-ING-GP` | description, key_modules, career_outcomes, source_url |
| 7 | `IIT-LIC-GLSI` | description, key_modules, career_outcomes |
| 8 | `IIT-LIC-RC` | description, key_modules, career_outcomes |
| 9 | `IIT-LIC-IOT` | description, key_modules, career_outcomes |
| 10 | `IIT-LIC-BD` | description, key_modules, career_outcomes |
| 11 | `IIT-LIC-SEER` | description, key_modules |
| 12 | `IIT-LIC-MECA` | description, key_modules, career_outcomes |
| 13 | `IIT-LIC-MSI` | description, key_modules |
| 17 | `ISB-LN-DA` | description, key_modules, source_url |
| 18 | `ISB-LN-BE` | description, key_modules, source_url |
| 25 | `ISB-LBA` | description, key_modules, career_outcomes, source_url |
| 26 | `ISB-MP-DM` | description, key_modules, career_outcomes, source_url |
| 27 | `ISB-MP-FEIF` | description, source_url |
| 28 | `ISB-MP-FI` | description, key_modules |
| 29 | `ISB-MP-MDRC` | description, key_modules |
| 30 | `ISB-MP-MMPA` | description, key_modules |
| 31 | `ISB-MBA` | description, key_modules, career_outcomes |

## Preservation checks

All 31 programme IDs and codes, institution references, and protected programme fields were preserved. Durations, credits, languages, start months, names, levels, labels and active flags were not changed. Admission requirements and accepted backgrounds were not enriched or reinterpreted.

| Protected records | Preserved count |
|---|---:|
| Institutions | 2 |
| Admission requirements | 31 |
| Accepted backgrounds | 116 |
| Tariffs, still unconfirmed | 20 |
| Fee rules | 4 |
| Pathways | 15 |
| Campaigns | 2 |
| Specializations | 0 |

All 190 non-programme catalogue rows remained unchanged. Programme reference mappings in admission requirements, applications, recommendations, pathways, source documents, tariffs, specializations and equivalence requests matched before and after the import.

The nine excluded programmes remained entirely unchanged, including their timestamps:

| ID | Programme code |
|---:|---|
| 14 | `IIT-MAST` |
| 15 | `IIT-ARCH` |
| 16 | `ISB-LN-DROIT` |
| 19 | `ISB-LN-IEF` |
| 20 | `ISB-LN-ETL` |
| 21 | `ISB-LN-TL` |
| 22 | `ISB-LN-COMPTA` |
| 23 | `ISB-LN-FIN` |
| 24 | `ISB-LN-RH` |

## Verification results

| Check | Actual result |
|---|---|
| Final pre-apply live comparison | Exact approved baseline and digest; zero unexpected drift or conflicts |
| Recovery protection | Transaction-consistent snapshot of all nine catalogue tables; 221 rows restored locally; forward rehearsal and guarded 22-row inverse reproduced the original snapshot exactly |
| PostgreSQL integration suite | **9 passed, 0 failed, 0 skipped**, PostgreSQL 16.16 in a disposable container |
| Actual first-run writes | 22 programme rows, 64 descriptive fields, 22 timestamps |
| Rollback and concurrency | Full rollback after a mid-import SQL failure; concurrent writer blocked |
| Drift and duplicate protection | Five drift cases and normalized duplicate detection passed |
| Transaction-level schema selection | Wrong session schema overridden inside the transaction and restored after dry run, import and repeat import |
| Second local import | Zero updates; timestamps unchanged |
| Live post-import field checks | All 64 values matched the approved dataset; protected rows and references unchanged |
| Second actual read-only dry run | **0 pending changes, 0 conflicts, 22 already-desired programmes** |
| Live public API verification | **24 successful read-only GET checks**; catalogue count remained 31 |
| Frontend type-check, lint and build | Passed |
| Rendered programme details | Six desktop pages and two mobile layouts passed; navigation and indicative eligibility interaction passed |
| Frontend error checks | No runtime errors or unexpected console errors in the final run |

The API checks used the existing catalogue/admission FastAPI routes with a live read-only database dependency. Representative programmes were `IIT-PREPA`, `IIT-ING-GI`, `IIT-LIC-GLSI`, `ISB-MP-FEIF`, `ISB-MBA` and unchanged `ISB-LN-DROIT`.

Rendered checks used the production frontend bundle locally with those captured live public API responses, at 1440×1000 and 390×844. They verified descriptions and the undated-source caveat, indicative module lists, outcomes, source links, preserved admission content and unconfirmed-tariff warnings. This was not a separate hosted frontend deployment or a test of authenticated candidate workflows. Anonymous session bootstrap was handled locally and never forwarded to an account write route.

The integration run emitted one nonfunctional pytest-cache permission warning; all nine assertions-based tests and their JUnit outcomes passed. Recovery and integration containers and their temporary data were removed. Initial offline database and selected backend regression runs remain documented separately in the [maintenance runbook](catalogue-enrichment.md); their historical skips do not mean these nine integration tests remain pending.

## Integrity and operational boundaries

The executed approval digest was:

```text
7a766bc1e92f04516ac5d0fd3283451f12bfaebbc3e6eb5cf76299b85b8b1281
```

The unchanged portable dataset SHA-256 was:

```text
2a02c4203a955c4372353a9064043680c1ed50b40b4b70ba081c73ac38562074
```

These are historical integrity identifiers, not credentials or permission to replay the import. The original baseline remains frozen, so an offline check describes the reviewed patch rather than the current database. The successful post-import dry run classified all 22 targets as already desired and required no writes.

Detailed operational reports, approvals, target fingerprints, recovery material, execution logs and screenshots remain outside version control. Recovery would require separate explicit authorization and current postimage/timestamp checks; it must not overwrite subsequent edits. The importer retains its live drift and approval checks for any future operation.

The deployment did not reset or reseed the database, execute `seed_demo.py`, modify real `.env` files, use `TEST_DATABASE_URL`, or perform Git commits, pushes or merges. Admissions changes, new-programme reconciliation, detailed tariff restructuring, demonstration campaigns/pathways and uncertain academic facts remain deferred as described in the runbook and field review.
