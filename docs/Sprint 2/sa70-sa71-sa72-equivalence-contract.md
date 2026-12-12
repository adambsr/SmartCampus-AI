# SA-70 → SA-71 → SA-72 · Equivalence data contract

Agreed between Adam (SA-70, SA-72) and Afra (SA-71) on 9 Dec 2026. The shared Pydantic models are in `backend/app/schemas/equivalence.py`, and both sides import them from there. Any change to this contract goes through both owners.

## 1. Responsibilities

| Piece | Owner | Storage |
|---|---|---|
| Candidate request, uploaded transcripts and syllabi, extracted and corrected subjects | Adam · SA-70 | SA-70 tables (migration **0012**) |
| Official cycle ingénieur study plans (target subjects) | Afra · SA-71 | `program_study_plan` + `program_subject` (migration **0017**, see [SA-71](sa71-correspondance-matieres.md)) |
| Matching algorithm | Afra · SA-71 | No table; returns a result object |
| Report, review states « à examiner / validé / refusé », final decision | Adam · SA-72 | SA-72 report table |

Interface: a Python service call, not an HTTP route.

```python
from app.services.equivalence_matching import compare
result: EquivalenceResult = compare(conn, request: EquivalenceInput, thresholds: MatchingThresholds | None = None)
```

**SA-71 extension (Agreed 12 Dec 2026 between Adam and Afra, backward compatible):**

- `EquivalenceInput.target_year` (default `1`) and `EquivalenceInput.target_track` (default `null`) choose the part of the official plan to cover. When that year has tracks (e.g. GI years 2–3: `GLID`, `ARSI`), a valid track is required: a missing or unknown track gives `insufficient_evidence`, never a rate silently computed on common subjects only.
- `EquivalenceResult.scope` (`ComparisonScope`) records what was compared: `target_year`, `track`, `study_plan_id`, title, source file, URL and SHA-256, `source_verified_at` (data checked against the original PDF), `source_academic_year` (printed in the PDF, if any), `confirmed_academic_year` (null until someone confirms the plan applies to that year), `required_subjects` and `excluded_optional_subjects`.
- `TargetSubject.code` is the official code when the plan prints one (Génie Civil), otherwise a stable key such as `IIT-ING-GI-S1-008`.

- One target program per request. A second program means a second request.
- Only an `admin` account can set « validé » or « refusé » (actor decision of 27 Nov 2026). The model, the candidate and the `interviewer` role cannot.
- Equivalence files stay private to the candidate's dossier and never enter the official RAG corpus (`source_document`).

## 2. Input · `EquivalenceInput` (SA-70 → SA-71)

| Field | Rule |
|---|---|
| `request_id`, `request_version` | `request_version` starts at 1 and increases at every candidate correction. It is copied into the result so SA-72 can mark a report as outdated. |
| `target_program_code` | Catalog program code, e.g. `IIT-ING-GI`. |
| `candidate_background` | Diploma, specialty, institution, ISO country code, graduation year. All optional. |
| `subjects[]` | Only subjects the candidate has reviewed. `subject_id` is unique and is SA-70's row id. |

Per subject (`CandidateSubject`):

- `name`: exactly as on the transcript. SA-71 normalises it itself.
- `hours`: `total`, `lecture`, `tutorial`, `practical` in hours. The parts must not exceed the total. If only parts are known, SA-71 uses their sum.
- `credits` with **`credit_system`** (`ects`, `tn_lmd`, `us_credit_hours`, `other`). `credit_system` is required whenever `credits` is given; no system is assumed.
- `grade` with `grade_scale` (both or neither; the grade cannot exceed the scale).
- **`passed` is nullable**: `null` when the transcript does not state it. A subject with `passed = false` is sent but never counted toward an equivalence.
- `description` and `keywords` come from the syllabus. They are optional, but without them the result says that matching relied on names and hours only.
- `origin`: `extracted`, `corrected` or `manual`.
- **`extraction_confidence`**: 0–1, or `null` when it cannot be measured reliably. Never invent a value.
- **`sources[]`**: `document_id` (SA-70 candidate document), `document_type` (`transcript`, `syllabus`, `diploma`, `other`), nullable `page_number`. A subject may cite both a transcript and a syllabus.

General rule: unknown values are `null`, never `0` or `""`.

## 3. Output · `EquivalenceResult` (SA-71 → SA-72)

| Field | Rule |
|---|---|
| `request_id`, `request_version`, `target_program_code` | Copied from the input. |
| `method`, `computed_at`, `thresholds` | Algorithm version and the thresholds used, stored with the report so old reports stay explainable. |
| `status` | `computed` or **`insufficient_evidence`** (no usable subject, or no verified study plan for the target). With `insufficient_evidence`, `overall_rate` is `null`. |
| `overall_rate`, `confidence` | Indicative rate 0–100 and `low`, `medium` or `high`. Never a decision. |
| `coverage` | Matched and required hours and credits. |
| `matches[]` | One per target subject with candidate support: `status` is `equivalent`, `partial` or `insufficient_evidence`; `score` 0–1 (`null` exactly when evidence is insufficient); `evidence` (content similarity, hours and credit ratios, passed); `reasons` (short French sentences). |
| `missing_subjects[]` | Target subjects with no candidate subject at all. |
| `unmatched_candidate_subject_ids[]` | Candidate subjects that support no target subject. |
| `warnings[]` | Short French sentences, e.g. missing syllabus, unknown credit system, unverified study plan. |

### Matching rules SA-71 commits to

- **Configurable thresholds**: defaults `equivalent ≥ 0.75` and `partial ≥ 0.5` (`MatchingThresholds`), passed to `compare` and recorded in the result.
- **No double counting**: a candidate subject's hours and credits count once in `coverage`, even if it supports several target subjects. When one candidate subject covers two targets, its hours are split between them, not reused in full.
- **Credits are compared only within the same `credit_system`**, or through an explicit conversion recorded in `warnings`. Otherwise `credits_ratio` is `null`.
- **Insufficient evidence is explicit**: no guessing from a bare name when hours, credits and content are all missing. The match gets `insufficient_evidence` and a reason.
- **Official data only**: target subjects come from verified official study plans. A program without a verified plan returns `insufficient_evidence` with a warning. Academic data is never invented.

## 4. Changes from the first draft (Adam's review, 9 Dec 2026)

- `document_id` replaced by `sources[]` (document id, type, nullable page).
- `credit_system` added.
- `passed` made nullable.
- `request_version` added to input and output.
- Explicit `insufficient_evidence` at result and match level, no double counting, `extraction_confidence` null when not measurable.
- Configurable thresholds stored with each result.
- Naming: the subject's value origin is `origin` (instead of `source`) to avoid confusion with `sources[]`. A target subject with no candidate support appears only in `missing_subjects`, not as a match with status `missing`.
