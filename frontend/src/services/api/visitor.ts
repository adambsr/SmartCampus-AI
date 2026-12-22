import { API_BASE_URL, apiClient } from './client'
import { ApiError, toApiError } from './api-error'

type GuestSession = { id: string; access_token: string; refresh_token: string; expires_at: string }
export type GroundedSource = {
  reference: number
  chunk_id: number
  document_id: number
  document_version: number
  title: string
  heading_path: string | null
  page_start: number | null
  page_end: number | null
  source_url: string | null
}
type Grounding = {
  status: 'answered' | 'insufficient_evidence' | 'clarification_needed'
  sources: GroundedSource[]
}
export type ChatMessage = {
  id: string
  role: string
  content: string
  language: string | null
  created_at: string
  grounding: Grounding | null
  protected_action?: ProtectedAction | null
  guided_step?: GuidedStep | null
}
export type GuidedStep = {
  kind: 'create_draft' | 'update_draft' | 'submit_application' | 'reserve_appointment'
  program_code: string | null
  application_id: number | null
}
export type ProtectedAction = {
  id: string
  tool_name: string
  status: 'pending' | 'executed' | 'cancelled' | 'expired' | 'failed'
  expires_at: string
  recap: string
  can_decide: boolean
  outcome_code: string | null
  outcome: null | {
    code: string
    resource_kind: 'application' | 'appointment' | 'equivalence_request'
    resource_id: number
    effect?: 'created' | 'updated' | 'existing' | null
    application_status?: string | null
    appointment_confirmed_at?: string | null
  }
}
export type MessageExchange = {
  user_message: ChatMessage
  assistant_message: ChatMessage & { role: 'assistant' }
}
export type ChatConversation = { id: string; visitor_session_id: string; status: string; created_at: string; messages: ChatMessage[]; guided_actions_enabled?: boolean }
type StoredGuest = { id: string; refresh_token: string; conversation_id?: string }
const KEY = 'smartcampus_guest_session'
let accessToken: string | null = null
let guestRefreshPromise: Promise<string> | null = null

export function pendingGuest(): StoredGuest | null {
  try { return JSON.parse(sessionStorage.getItem(KEY) || 'null') as StoredGuest | null } catch { return null }
}

function saveGuest(value: StoredGuest) { sessionStorage.setItem(KEY, JSON.stringify(value)) }
export function clearGuest() { sessionStorage.removeItem(KEY); accessToken = null }

async function guestRequest<T>(path: string, method: 'GET' | 'POST', body?: unknown): Promise<T> {
  const send = (token: string) => fetch(`${API_BASE_URL}${path}`, {
    method, credentials: 'include',
    headers: { Accept: 'application/json', Authorization: `Bearer ${token}`, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let response = await send(await guestAccessToken())
  if (response.status === 401) response = await send(await refreshGuest())
  const payload = await response.json().catch(() => null)
  if (!response.ok) throw toApiError(response, payload)
  return payload as T
}

export async function guestAccessToken(): Promise<string> {
  if (accessToken) return accessToken
  return refreshGuest()
}

export async function validateGuestSession(): Promise<void> {
  await refreshGuest()
}

async function refreshGuest(): Promise<string> {
  if (guestRefreshPromise) return guestRefreshPromise
  const saved = pendingGuest()
  if (!saved) throw new Error('No guest session')
  guestRefreshPromise = apiClient.post<GuestSession>(`/api/v1/visitor-sessions/${saved.id}/refresh`, { refresh_token: saved.refresh_token }).then(({ data }) => {
    saveGuest({ ...saved, refresh_token: data.refresh_token })
    accessToken = data.access_token
    return data.access_token
  }).finally(() => { guestRefreshPromise = null })
  return guestRefreshPromise
}

export async function startGuestConversation(language: 'fr' | 'tn' | 'arabizi' = 'fr'): Promise<ChatConversation> {
  const { data } = await apiClient.post<GuestSession>('/api/v1/visitor-sessions', { language })
  accessToken = data.access_token
  saveGuest({ id: data.id, refresh_token: data.refresh_token })
  const conversation = await guestRequest<ChatConversation>('/api/v1/conversations', 'POST', { channel: 'text', language })
  saveGuest({ ...(pendingGuest() || { id: data.id, refresh_token: data.refresh_token }), conversation_id: conversation.id })
  return conversation
}

export async function currentGuestConversation() {
  const saved = pendingGuest()
  if (!saved?.conversation_id) return null
  return guestRequest<ChatConversation>(`/api/v1/conversations/${saved.conversation_id}`, 'GET')
}

export async function sendGuestMessage(conversationId: string, content: string) {
  return guestRequest<MessageExchange>(`/api/v1/conversations/${conversationId}/messages`, 'POST', { content, content_type: 'text' })
}

export function conversationSendError(error: unknown): string {
  const code = error instanceof ApiError ? error.code : ''
  switch (code) {
    case 'LLM_TIMEOUT':
    case 'EMBEDDING_TIMEOUT':
      return 'L’assistant met trop de temps à répondre. Réessayez dans un instant.'
    case 'LLM_UNAVAILABLE':
    case 'LLM_INVALID_RESPONSE':
    case 'EMBEDDING_UNAVAILABLE':
    case 'EMBEDDING_INVALID_RESPONSE':
    case 'GROUNDED_ANSWER_BUSY':
      return 'L’assistant est temporairement indisponible. Réessayez dans un instant.'
    case 'LLM_INPUT_TOO_LONG':
      return 'Votre message est trop long. Raccourcissez-le puis réessayez.'
    case 'CONVERSATION_CHANGED':
      return 'Un échange a été ajouté entre-temps. Vérifiez l’historique puis réessayez.'
    case 'GROUNDED_SOURCES_CHANGED':
      return 'Les sources ont changé pendant la réponse. Réessayez.'
    default:
      return error instanceof ApiError ? error.message : 'Impossible d’envoyer le message.'
  }
}

export async function linkGuestSession() {
  const saved = pendingGuest()
  if (!saved) throw new Error('No guest session')
  const visitorToken = await refreshGuest()
  const { data } = await apiClient.postAuthenticatedWithHeaders<{ conversation_count: number }>(
    `/api/v1/visitor-sessions/${saved.id}/link`, { consent: true }, { 'X-Visitor-Session-Token': visitorToken },
  )
  clearGuest()
  return data
}
