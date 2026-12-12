import { apiClient } from './client'

export type Background = {
  diploma: string | null
  specialty: string | null
  institution_name: string | null
  country: string | null
  graduation_year: number | null
}

export type DocumentKind = 'transcript' | 'syllabus'
export type CreditSystem = 'ects' | 'tn_lmd' | 'us_credit_hours' | 'other'
export type Source = { document_id: number; document_type: DocumentKind; page_number: number | null }
export type AcademicHours = Record<'total' | 'lecture' | 'tutorial' | 'practical', number | null>
export type SubjectFields = {
  name: string
  language: string | null
  level: string | null
  semester: number | null
  academic_year: string | null
  hours: AcademicHours | null
  credits: number | null
  credit_system: CreditSystem | null
  coefficient: number | null
  grade: number | null
  grade_scale: number | null
  passed: boolean | null
  description: string | null
  keywords: string[]
  sources: Source[]
}

export type Subject = SubjectFields & {
  subject_id: number
  origin: 'extracted' | 'corrected' | 'manual'
  extraction_confidence: null
  evidence: (Source & { snippets: Record<string, string> })[]
}

export type AcademicDocument = {
  id: number
  document_type: DocumentKind
  original_name: string
  format: 'pdf' | 'docx'
  size_bytes: number
  page_count: number | null
  parse_status: 'complete' | 'partial' | 'needs_ocr' | 'unreadable' | null
  academic_status: 'pending' | 'extracted' | 'partial' | 'no_data' | 'failed' | 'skipped'
  diagnostics: { code: string; page_number: number | null }[]
  superseded_at: string | null
}

export type EquivalenceSummary = {
  id: number
  target_program_code: string
  target_program_name: string
  target_institution: string
  target_year: number
  target_track: string | null
  request_version: number
  confirmed_at: string | null
}

export type EquivalenceDossier = EquivalenceSummary & {
  candidate_background: Background
  documents: AcademicDocument[]
  subjects: Subject[]
  has_reports: boolean
}

export type TargetSelection = Pick<EquivalenceSummary, 'target_program_code' | 'target_year' | 'target_track'>
export type TargetOptions = {
  program_code: string
  has_verified_plan: boolean
  years: { target_year: number; tracks: string[] }[]
}
export type ReviewStatus = 'pending_review' | 'approved' | 'rejected'
export type FinalOutcome = Exclude<ReviewStatus, 'pending_review'>
export type ReportSummary = TargetSelection & {
  id: number
  request_id: number
  request_version: number
  created_at: string
  review_status: ReviewStatus
  stale_reason: 'dossier_changed' | 'curriculum_changed' | 'comparison_changed' | 'newer_report' | null
  comparison_status: 'computed' | 'insufficient_evidence'
}
type TargetSubject = {
  code: string
  name: string
  semester: number | null
  hours: number | null
  credits: number | null
  credit_system: CreditSystem | null
}
type Comparison = {
  status: ReportSummary['comparison_status']
  overall_rate: number | null
  confidence: 'low' | 'medium' | 'high' | null
  computed_at: string
  method: string
  thresholds: { equivalent: number; partial: number }
  scope: {
    target_year: number
    track: string | null
    study_plan_id: number | null
    study_plan_title: string | null
    source_file: string | null
    source_url: string | null
    source_sha256: string | null
    source_verified_at: string | null
    source_academic_year: string | null
    confirmed_academic_year: string | null
    required_subjects: number
    excluded_optional_subjects: number
  } | null
  coverage: { matched_hours: number | null; required_hours: number | null; matched_credits: number | null; required_credits: number | null }
  matches: {
    target_subject: TargetSubject
    status: 'equivalent' | 'partial' | 'insufficient_evidence'
    score: number | null
    candidate_subject_ids: number[]
    evidence: {
      content_similarity: number | null
      hours_ratio: number | null
      credits_ratio: number | null
      passed: boolean | null
    }
    reasons: string[]
  }[]
  missing_subjects: TargetSubject[]
  unmatched_candidate_subject_ids: number[]
  warnings: string[]
}
type ReportDecision = { outcome: FinalOutcome; justification: string; decided_at: string }
export type ReportDetail = ReportSummary & {
  input: TargetSelection & { candidate_background: Background; subjects: Omit<Subject, 'evidence' | 'extraction_confidence'>[] }
  comparison: Comparison
  document_references: { document_id: number; document_type: DocumentKind; sha256: string }[]
  decision: ReportDecision | null
}
type AdminReportSummary = ReportSummary & { candidate_id: number; candidate_name: string }
export type AdminReportDetail = AdminReportSummary & ReportDetail & {
  decision: (ReportDecision & { reviewer_id: number }) | null
}
type Page<T> = { items: T[]; total: number }

const base = '/api/v1/candidates/me/equivalence-requests'
const adminReports = '/api/v1/admin/equivalence-reports'
const versioned = (id: number, version: number, suffix = '') => base + '/' + id + suffix + '?expected_version=' + version

export const equivalenceApi = {
  list: (limit: number, offset: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<{ items: EquivalenceSummary[]; total: number }>(base + '?limit=' + limit + '&offset=' + offset, signal),
  detail: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<EquivalenceDossier>(base + '/' + id, signal),
  create: (target: TargetSelection) => apiClient.postAuthenticated<EquivalenceDossier>(base, target),
  update: (id: number, version: number, target: TargetSelection, background: Background) =>
    apiClient.patchAuthenticated<EquivalenceDossier>(versioned(id, version), {
      ...target, candidate_background: background,
    }),
  upload: (id: number, version: number, form: FormData, replacement?: number) => {
    const suffix = replacement === undefined ? '/documents' : '/documents/' + replacement + '/replacement'
    return apiClient.postAuthenticated<EquivalenceDossier>(versioned(id, version, suffix), form)
  },
  extract: (id: number, version: number, documentId: number) =>
    apiClient.postAuthenticated<EquivalenceDossier>(versioned(id, version, '/documents/' + documentId + '/extract')),
  download: (id: number, documentId: number) =>
    apiClient.downloadAuthenticated(base + '/' + id + '/documents/' + documentId + '/file'),
  saveSubject: (id: number, version: number, fields: SubjectFields, subjectId?: number) =>
    subjectId === undefined
      ? apiClient.postAuthenticated<EquivalenceDossier>(versioned(id, version, '/subjects'), fields)
      : apiClient.patchAuthenticated<EquivalenceDossier>(versioned(id, version, '/subjects/' + subjectId), fields),
  removeSubject: (id: number, version: number, subjectId: number) =>
    apiClient.deleteAuthenticated<EquivalenceDossier>(versioned(id, version, '/subjects/' + subjectId)),
  confirm: (id: number, version: number) =>
    apiClient.postAuthenticated<EquivalenceDossier>(versioned(id, version, '/confirm'), { confirmed: true }),
  targetOptions: (code: string, signal?: AbortSignal) =>
    apiClient.getAuthenticated<TargetOptions>(base + '/target-options?program_code=' + encodeURIComponent(code), signal),
  reports: (id: number, limit: number, offset: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<Page<ReportSummary>>(base + '/' + id + '/reports?limit=' + limit + '&offset=' + offset, signal),
  report: (id: number, reportId: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<ReportDetail>(base + '/' + id + '/reports/' + reportId, signal),
  generate: (id: number, version: number) =>
    apiClient.postAuthenticated<ReportDetail>(versioned(id, version, '/reports')),
}

export const equivalenceReviewApi = {
  list: (status: ReviewStatus, includeStale: boolean, limit: number, offset: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<Page<AdminReportSummary>>(adminReports +
      '?' + new URLSearchParams({ review_status: status, include_stale: String(includeStale), limit: String(limit), offset: String(offset) }), signal),
  detail: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<AdminReportDetail>(adminReports + '/' + id, signal),
  decide: (id: number, outcome: FinalOutcome, justification: string) =>
    apiClient.postAuthenticated<AdminReportDetail>(adminReports + '/' + id + '/decision', { outcome, justification }),
}
