import { useCallback, useState } from 'react'
import { ApiError } from '../../services/api/api-error'
import { appointmentApi, appointmentError, appointmentTime, type Appointment } from '../../services/api/appointments'
import type { Application } from '../../services/api/candidate'
import { AppointmentPageNavigation } from './AppointmentPageNavigation'
import { LoadState } from './LoadState'
import { Modal } from './Modal'
import { useAppointmentPage } from './useAppointmentPage'

export function CandidateAppointments({ refresh }: Readonly<{ refresh: number }>) {
  const page = useAppointmentPage(appointmentApi.candidateAppointments, refresh)
  return <section className="sc-panel sc-candidate-appointments">
    <h2>Mes rendez-vous</h2>
    <LoadState loading={page.loading} error={page.error} retry={page.retry}
      empty={page.items.length === 0 ? 'Aucun rendez-vous confirmé.' : undefined}>
      <ul className="sc-simple-list">{page.items.map((appointment) => <li key={appointment.id}>
        <div><strong>{appointment.institution_code} · Rendez-vous n° {appointment.id}</strong><p>{appointmentTime(appointment)}</p><small>Candidature n° {appointment.application_id}</small></div>
        <span>Confirmé</span>
      </li>)}</ul>
    </LoadState>
    <AppointmentPageNavigation {...page} />
  </section>
}

export function BookingDialog({ application, close, onBooked, onChanged }: Readonly<{
  application: Application
  close: () => void
  onBooked: (receipt: Appointment) => void
  onChanged: () => void
}>) {
  const load = useCallback((offset: number, signal: AbortSignal) =>
    appointmentApi.available(application.id, offset, signal), [application.id])
  const page = useAppointmentPage(load)
  const [slotId, setSlotId] = useState<number | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const selectedSlot = page.items.find(({ id }) => id === slotId)

  async function confirm() {
    if (slotId === null || !selectedSlot || busy) return
    setBusy(true)
    setError('')
    try {
      const { data } = await appointmentApi.confirm(application.id, slotId)
      onBooked(data)
    } catch (caught) {
      setError(appointmentError(caught, 'Confirmation impossible. Réessayez.'))
      if (caught instanceof ApiError && ['SLOT_UNAVAILABLE', 'SLOT_NOT_FOUND', 'APPOINTMENT_OVERLAP', 'APPLICATION_ALREADY_BOOKED', 'APPLICATION_NOT_BOOKABLE'].includes(caught.code)) {
        setSlotId(null)
        page.reloadFirst()
        if (caught.code === 'APPLICATION_ALREADY_BOOKED' || caught.code === 'APPLICATION_NOT_BOOKABLE') onChanged()
      }
    } finally {
      setBusy(false)
    }
  }

  return <Modal title="Prendre rendez-vous" close={() => { if (!busy) close() }}>
    <p>{application.program_name} · {application.institution_code} · Heure de Tunis</p>
    <LoadState loading={page.loading} error={page.error} retry={page.retry}
      empty={page.items.length === 0 ? 'Aucun créneau disponible.' : undefined}>
      <fieldset className="sc-form sc-appointment-options" disabled={busy}>
        <legend>Choisir un créneau</legend>
        {page.items.map((slot) => <label className="sc-check" key={slot.id}>
          <input type="radio" name="appointment-slot" checked={slot.id === slotId} onChange={() => {
            setSlotId(slot.id)
            setError('')
          }} />
          {appointmentTime(slot)}
        </label>)}
      </fieldset>
    </LoadState>
    <AppointmentPageNavigation {...page} hasNext={page.hasNext && !busy} hasPrevious={page.hasPrevious && !busy} />
    {selectedSlot && <p role="status">Créneau choisi : {selectedSlot.institution_code} · {appointmentTime(selectedSlot)} (heure de Tunis).</p>}
    {error && <p className="sc-error" role="alert">{error}</p>}
    <div className="sc-actions">
      <button type="button" className="sc-button" disabled={!selectedSlot || busy} onClick={confirm}>
        {busy ? 'Confirmation…' : 'Confirmer le rendez-vous'}
      </button>
    </div>
  </Modal>
}
