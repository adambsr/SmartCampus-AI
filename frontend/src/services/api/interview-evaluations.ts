import { apiClient } from './client'

export type EvaluationStatus = 'pending' | 'running' | 'completed' | 'failed'
export type StaffInterviewEvaluation = {
  evaluation_id: string
  attempt_id: string
  application_id: number
  candidate_id: number
  candidate_name: string
  institution_code: string
  generation: number
  status: EvaluationStatus
  requested_at: string
  started_at: string | null
  completed_at: string | null
  requested_by: number
  evaluator: 'ollama'
  model: string
  evaluator_version: string
  failure_code: string | null
  reviewed_by: number | null
  reviewed_at: string | null
  report: {
    attempt_id: string
    application_id: number
    generation: number
    question_results: {
      turn_id: string
      sequence: number
      question_id: string
      question_version: number
      prompt: string
      answer_type: 'single_choice' | 'free_text'
      candidate_answer: { type: 'single_choice'; option_id: string } | { type: 'free_text'; text: string } | null
      reference_answer: string | null
      correct_option_id: string | null
      answer_assessment: string
      status: 'assessed' | 'unassessable'
      earned_points: number | null
      max_points: number
      feedback: string
      criteria: { code: string; competency_code: string; description: string; score: number | null; max_points: number; assessment: string; explanation: string; evidence: { turn_id: string; quote: string }[] }[]
    }[]
    summary: { level_summary: string; strengths: { text: string; evidence: { turn_id: string; quote: string }[] }[]; difficulties: { text: string; evidence: { turn_id: string; quote: string }[] }[]; motivation_observations: { text: string; evidence: { turn_id: string; quote: string }[] }[]; support_suggestions: { text: string; evidence: { turn_id: string; quote: string }[] }[] }
  } | null
}
export type StaffInterviewEvaluationList = {
  items: Omit<StaffInterviewEvaluation, 'report' | 'started_at' | 'requested_by' | 'evaluator' | 'model' | 'evaluator_version' | 'failure_code'>[]
  total: number
}

const adminPath = '/api/v1/admin'
const interviewerPath = (applicationId: number) => `/api/v1/interviewers/me/applications/${applicationId}/interview-evaluations`

export const interviewEvaluationApi = {
  adminList: (status?: EvaluationStatus, signal?: AbortSignal) =>
    apiClient.getAuthenticated<StaffInterviewEvaluationList>(`${adminPath}/interview-evaluations${status ? `?status=${status}` : ''}`, signal),
  adminDetail: (evaluationId: string, signal?: AbortSignal) =>
    apiClient.getAuthenticated<StaffInterviewEvaluation>(`${adminPath}/interview-evaluations/${encodeURIComponent(evaluationId)}`, signal),
  forInterviewer: (applicationId: number, signal?: AbortSignal) =>
    apiClient.getAuthenticated<StaffInterviewEvaluation>(interviewerPath(applicationId), signal),
  request: (applicationId: number) => apiClient.postAuthenticated<StaffInterviewEvaluation>(
    `${interviewerPath(applicationId)}`,
  ),
  adminRequest: (applicationId: number) => apiClient.postAuthenticated<StaffInterviewEvaluation>(
    `${adminPath}/applications/${applicationId}/interview-evaluations`,
  ),
  review: (evaluationId: string, applicationId?: number) => apiClient.postAuthenticated<StaffInterviewEvaluation>(
    applicationId === undefined
      ? `${adminPath}/interview-evaluations/${encodeURIComponent(evaluationId)}/review`
      : `${interviewerPath(applicationId)}/${encodeURIComponent(evaluationId)}/review`,
  ),
  retry: (evaluationId: string, applicationId?: number) => apiClient.postAuthenticated<StaffInterviewEvaluation>(
    applicationId === undefined
      ? `${adminPath}/interview-evaluations/${encodeURIComponent(evaluationId)}/retry`
      : `${interviewerPath(applicationId)}/${encodeURIComponent(evaluationId)}/retry`,
  ),
  regenerate: (evaluationId: string, applicationId?: number) => apiClient.postAuthenticated<StaffInterviewEvaluation>(
    applicationId === undefined
      ? `${adminPath}/interview-evaluations/${encodeURIComponent(evaluationId)}/regenerate`
      : `${interviewerPath(applicationId)}/${encodeURIComponent(evaluationId)}/regenerate`,
  ),
}
