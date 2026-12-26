import { apiClient } from './client'
import type { ChatConversation, MessageExchange } from './visitor'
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
export type GuidedProposal =
  | { tool_name: 'create_or_resume_draft'; arguments: ApplicationSelection }
  | { tool_name: 'update_application_draft'; arguments: ApplicationDraftUpdate & { application_id: number } }
  | { tool_name: 'submit_application'; arguments: { application_id: number; consent: true } }
  | { tool_name: 'reserve_appointment'; arguments: { application_id: number; slot_id: number } }

export type ConversationSummary = { id: string; visitor_session_id: string; status: string; created_at: string }
export type InterviewQuestion = {
  question_id: string
  version: number
  prompt: string
  answer_type: 'single_choice' | 'free_text'
  options: { id: string; text: string }[] | null
}
export type InterviewState = {
  attempt_id: string
  application_id: number
  status: 'in_progress' | 'completed'
  answered_count: number
  total_questions: number
  current_turn_id: string | null
  current_turn_number: number | null
  current_question: InterviewQuestion | null
}
export type InterviewAnswer =
  | { type: 'single_choice'; option_id: string }
  | { type: 'free_text'; text: string }

export type CandidateInterviewEvaluation = {
  evaluation_id: string
  attempt_id: string
  application_id: number
  generation: number
  completed_at: string
  question_results: { sequence: number; earned_points: number | null; max_points: number; status: 'assessed' | 'unassessable'; feedback: string }[]
  level_summary: string
  strengths: string[]
  difficulties: string[]
  motivation_observations: string[]
  support_suggestions: string[]
}
const applicationPath = '/api/v1/candidates/me/applications'

export const candidateApi = {
  profile: (signal?: AbortSignal) => apiClient.getAuthenticated<CandidateDossier>('/api/v1/candidates/me', signal),
  applications: (signal?: AbortSignal) => apiClient.getAuthenticated<{ items: Application[] }>(applicationPath, signal),
  startOrResumeInterview: (id: number) => apiClient.postAuthenticated<InterviewState>(`${applicationPath}/${id}/interview`),
  interview: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<InterviewState>(`${applicationPath}/${id}/interview`, signal),
  answerInterview: (id: number, turnId: string, answer: InterviewAnswer) =>
    apiClient.postAuthenticated<InterviewState>(`${applicationPath}/${id}/interview/answers`, { turn_id: turnId, answer }),
  interviewEvaluation: (id: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<CandidateInterviewEvaluation>(`${applicationPath}/${id}/interview-evaluation`, signal),
  application: (id: number, signal?: AbortSignal) => apiClient.getAuthenticated<ApplicationDetail>(`${applicationPath}/${id}`, signal),
  createApplication: (selection: ApplicationSelection) => apiClient.postAuthenticated<ApplicationDetail>(applicationPath, selection),
  saveApplication: (id: number, draft: ApplicationDraftUpdate) => apiClient.patchAuthenticated<ApplicationDetail>(`${applicationPath}/${id}`, draft),
  submitApplication: (id: number) => apiClient.postAuthenticated<ApplicationDetail>(`${applicationPath}/${id}/submit`, { consent: true }),
  conversations: (signal?: AbortSignal) => apiClient.getAuthenticated<{ items: ConversationSummary[] }>('/api/v1/candidates/me/conversations', signal),
  conversation: (id: string) => apiClient.getAuthenticated<ChatConversation>(`/api/v1/candidates/me/conversations/${encodeURIComponent(id)}`),
  send: (id: string, content: string) => apiClient.postAuthenticated<MessageExchange>(`/api/v1/candidates/me/conversations/${encodeURIComponent(id)}/messages`, { content, content_type: 'text' }),
  propose: (id: string, proposal: GuidedProposal, expectedLatestMessageId: string | null) =>
    apiClient.postAuthenticated<MessageExchange>(
      `/api/v1/candidates/me/conversations/${encodeURIComponent(id)}/actions/proposals`,
      { ...proposal, expected_latest_message_id: expectedLatestMessageId },
    ),
  decide: (id: string, actionId: string, decision: 'confirm' | 'cancel') =>
    apiClient.postAuthenticated<MessageExchange>(
      `/api/v1/candidates/me/conversations/${encodeURIComponent(id)}/actions/${encodeURIComponent(actionId)}/decision`,
      { decision },
    ),
}
