import { ApiError } from './api-error'
import { apiClient } from './client'

export function managementError(error: unknown) {
  const labels: Record<string, string> = {
    DOCUMENT_UNCHANGED: 'Ce fichier est identique à la version actuelle.', DOCUMENT_WITHDRAWN: 'Republiez ce document avant de remplacer son fichier.',
    INVALID_DOCUMENT_FILE: 'Fichier invalide. Utilisez un PDF ou DOCX lisible respectant la taille maximale.', NO_FAILED_INDEX_JOB: 'Aucun traitement échoué ne peut être relancé.',
    FORBIDDEN: 'Vous ne disposez pas des droits nécessaires.', CATALOGUE_CONFLICT: 'Ces données ont changé. Rechargez la fiche avant de réessayer.',
    VALIDATION_ERROR: 'Vérifiez les champs et les formats saisis.', CATALOGUE_VALIDATION_FAILED: 'Les données ou leurs références ne permettent pas cette opération.',
  }
  return error instanceof ApiError ? `${labels[error.code] ?? 'Opération impossible. Vérifiez les informations puis actualisez la page.'}${error.requestId ? ` Référence : ${error.requestId}` : ''}` : 'Impossible de joindre le service.'
}
export const documentTypes: Record<string, string> = { academic_program: 'Formation', study_plan: 'Plan d’études', registration: 'Inscription', tuition_fees: 'Frais de scolarité', scholarship: 'Bourse', regulation: 'Règlement', career: 'Débouchés', student_services: 'Services étudiants', international: 'International', research: 'Recherche', brochure: 'Brochure', university_info: 'Établissement', general_page: 'Page générale', pdf_document: 'Autre document PDF' }
export const publicationLabels: Record<string, string> = { draft: 'Brouillon', published: 'Publié', withdrawn: 'Retiré' }
export type OfficialDocument = { id: number; title: string; institution: string; document_type: string; version: number; publication_status: string; processing_status: string; program_code: string | null; language: string | null; academic_year: string | null; source_url: string | null; has_file: boolean; updated_at: string; files?: { version: number; original_name: string; size_bytes: number; uploaded_at: string }[]; indexing?: IndexSummary }
export type IndexJob = { id: number; action: string; status: string; result: string | null; attempts: number; error_code: string | null; error_message: string | null; created_at: string; started_at: string | null; finished_at: string | null; chunks_stored: number | null }
export type IndexSummary = { indexed_passages: number; latest_job: IndexJob | null }
export const documentsApi = {
  list: (params: URLSearchParams, signal?: AbortSignal) => apiClient.getAuthenticated<{ total: number; items: OfficialDocument[] }>(`/api/v1/admin/documents?${params}`, signal),
  detail: (id: string) => apiClient.getAuthenticated<OfficialDocument>(`/api/v1/admin/documents/${id}`),
  upload: (body: FormData) => apiClient.postAuthenticated<OfficialDocument>('/api/v1/admin/documents', body),
  update: (id: string, body: unknown) => apiClient.patchAuthenticated<OfficialDocument>(`/api/v1/admin/documents/${id}`, body),
  action: (id: string, action: string, body?: FormData) => apiClient.postAuthenticated<OfficialDocument>(`/api/v1/admin/documents/${id}/${action}`, body),
  jobs: (id: string) => apiClient.getAuthenticated<IndexSummary & { items: IndexJob[] }>(`/api/v1/admin/documents/${id}/index-jobs`),
  changes: (id: string) => apiClient.getAuthenticated<{ items: { id: number; change_type: string; document_version: number; changed_at: string; changed_fields: string[] }[] }>(`/api/v1/admin/documents/${id}/changes`),
  retry: (id: string) => apiClient.postAuthenticated<{ retried_job_ids: number[] }>(`/api/v1/admin/documents/${id}/index-jobs/retry`),
}
export async function downloadDocument(id: string, version: number) {
  const { data } = await apiClient.downloadAuthenticated(`/api/v1/admin/documents/${id}/file?version=${version}`)
  const url = URL.createObjectURL(data); const a = document.createElement('a'); a.href = url; a.download = `document-${id}-v${version}`; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function indexLabel(job: IndexJob | null | undefined) {
  if (!job) return 'Aucun traitement enregistré'
  if (job.status === 'done') return ({ indexed: 'Indexé', removed: 'Passages retirés', superseded: 'Traitement remplacé par une version plus récente' } as Record<string, string>)[job.result ?? ''] ?? 'Traitement terminé'
  return ({ pending: 'En attente', running: 'En cours', failed: 'Échec' } as Record<string, string>)[job.status] ?? 'État inconnu'
}
