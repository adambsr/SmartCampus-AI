import { apiClient } from './client'
import type { ChatConversation } from './visitor'
import type { CandidateDossier } from './staff'

export type Application = { id: number; program_id: number; program_name: string; institution_code: string; status: string; consent_at: string | null; submitted_at: string | null }
const statuses: Record<string, string> = {
  draft: 'Brouillon', submitted: 'Demande transmise', qcm_pending: 'QCM en attente',
  interview_scheduled: 'Entretien planifié', accepted: 'Acceptée', waitlisted: 'Liste d’attente',
  rejected: 'Refusée', enrolled: 'Inscription finalisée', abandoned: 'Abandonnée',
}
export const applicationStatusLabel = (status: string) => statuses[status] ?? status

export type ApplicationProfile = {
  full_name: string
  email: string
  current_level: string | null
  bac_section: string | null
  last_diploma: string | null
  last_diploma_specialty: string | null
}
export type ApplicationDetail = Application & {
  program_code: string
  campaign_academic_year: string | null
  profile: ApplicationProfile
  submission_issues: { field: string; reason: string }[]
  eligibility_guidance: {
    source_url: string
    entry_level: string
    comparisons: { field: string; result: 'listed' | 'not_listed' }[]
  } | null
}
type ApplicationSelection = { program_code: string; campaign_academic_year?: string | null }
type ApplicationDraftUpdate = Partial<ApplicationSelection> & {
  profile?: Partial<Omit<ApplicationProfile, 'email'>>
}

export type ConversationSummary = { id: string; visitor_session_id: string; status: string; created_at: string }
const applicationPath = '/api/v1/candidates/me/applications'

export const candidateApi = {
  profile: (signal?: AbortSignal) => apiClient.getAuthenticated<CandidateDossier>('/api/v1/candidates/me', signal),
  applications: (signal?: AbortSignal) => apiClient.getAuthenticated<{ items: Application[] }>(applicationPath, signal),
  application: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<ApplicationDetail>(`${applicationPath}/${id}`, signal),
  createApplication: (selection: ApplicationSelection) => apiClient.postAuthenticated<ApplicationDetail>(applicationPath, selection),
  saveApplication: (id: number, draft: ApplicationDraftUpdate) => apiClient.patchAuthenticated<ApplicationDetail>(`${applicationPath}/${id}`, draft),
  submitApplication: (id: number) => apiClient.postAuthenticated<ApplicationDetail>(`${applicationPath}/${id}/submit`, { consent: true }),
  conversations: (signal?: AbortSignal) => apiClient.getAuthenticated<{ items: ConversationSummary[] }>('/api/v1/candidates/me/conversations', signal),
  conversation: (id: string) => apiClient.getAuthenticated<ChatConversation>(`/api/v1/candidates/me/conversations/${encodeURIComponent(id)}`),
  send: (id: string, content: string) => apiClient.postAuthenticated<ChatConversation['messages'][number]>(`/api/v1/candidates/me/conversations/${encodeURIComponent(id)}/messages`, { content, content_type: 'text' }),
}
