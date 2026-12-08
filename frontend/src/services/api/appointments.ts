import { ApiError } from './api-error'
import { apiClient } from './client'

export type AvailableSlot = {
  id: number
  institution_code: string
  starts_at: string
  ends_at: string
}

export type InterviewerSlot = AvailableSlot & {
  appointment: { id: number; candidate_id: number; application_id: number; confirmed_at: string } | null
}

export type Appointment = AvailableSlot & {
  application_id: number
  slot_id: number
  confirmed_at: string
}

type SlotInput = {
  institution_code: string
  starts_at_local: string
  ends_at_local: string
}

const candidatePath = '/api/v1/candidates/me'
const staffPath = '/api/v1/interviewers/me/appointment-slots'
export const appointmentPageSize = 10
const page = (offset: number) => `?limit=${appointmentPageSize + 1}&offset=${offset}`

export const appointmentApi = {
  available: (applicationId: number, offset: number, signal: AbortSignal) =>
    apiClient.getAuthenticated<{ items: AvailableSlot[] }>(
      `${candidatePath}/applications/${applicationId}/appointment-slots${page(offset)}`, signal,
    ),
  confirm: (applicationId: number, slotId: number) =>
    apiClient.postAuthenticated<Appointment>(
      `${candidatePath}/applications/${applicationId}/appointment`, { slot_id: slotId, confirm: true },
    ),
  candidateAppointments: (offset: number, signal: AbortSignal) =>
    apiClient.getAuthenticated<{ items: Appointment[] }>(`${candidatePath}/appointments${page(offset)}`, signal),
  interviewerSlots: (offset: number, signal: AbortSignal) =>
    apiClient.getAuthenticated<{ items: InterviewerSlot[] }>(`${staffPath}${page(offset)}`, signal),
  publish: (input: SlotInput) => apiClient.postAuthenticated<InterviewerSlot>(staffPath, input),
}

const dateTime = new Intl.DateTimeFormat('fr-FR', {
  dateStyle: 'medium', timeStyle: 'short', timeZone: 'Africa/Tunis',
})

export function appointmentTime(slot: AvailableSlot) {
  return dateTime.formatRange(new Date(slot.starts_at), new Date(slot.ends_at))
}

const errorLabels: Record<string, string> = {
  SLOT_UNAVAILABLE: 'Ce créneau est désormais indisponible. Choisissez un autre créneau.',
  SLOT_NOT_FOUND: 'Ce créneau est indisponible pour cette candidature.',
  SLOT_OVERLAP: 'Ce créneau chevauche un créneau que vous avez déjà publié.',
  APPOINTMENT_OVERLAP: 'Ce créneau chevauche un de vos rendez-vous.',
  APPLICATION_ALREADY_BOOKED: 'Cette candidature a déjà un rendez-vous confirmé.',
  APPLICATION_NOT_BOOKABLE: 'Une candidature soumise est nécessaire pour réserver.',
  INSTITUTION_NOT_FOUND: 'Cet établissement est indisponible.',
  VALIDATION_ERROR: 'Vérifiez les informations saisies.',
}

export function appointmentError(error: unknown, fallback: string) {
  if (!(error instanceof ApiError)) return fallback
  if (error.code === 'INVALID_SLOT_TIME') {
    return error.details.some(({ reason }) => reason === 'future_start_required')
      ? 'Le début du créneau doit être dans le futur.'
      : 'La fin du créneau doit être après le début.'
  }
  return errorLabels[error.code] ?? fallback
}
