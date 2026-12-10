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
  request_version: number
  confirmed_at: string | null
}

export type EquivalenceDossier = EquivalenceSummary & {
  candidate_background: Background
  documents: AcademicDocument[]
  subjects: Subject[]
}

const base = '/api/v1/candidates/me/equivalence-requests'
const versioned = (id: number, version: number, suffix = '') => base + '/' + id + suffix + '?expected_version=' + version

export const equivalenceApi = {
  list: (limit: number, offset: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<{ items: EquivalenceSummary[]; total: number }>(base + '?limit=' + limit + '&offset=' + offset, signal),
  detail: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<EquivalenceDossier>(base + '/' + id, signal),
  create: (code: string) => apiClient.postAuthenticated<EquivalenceDossier>(base, { target_program_code: code }),
  update: (id: number, version: number, code: string, background: Background) =>
    apiClient.patchAuthenticated<EquivalenceDossier>(versioned(id, version), {
      target_program_code: code, candidate_background: background,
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
}
