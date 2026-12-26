import { useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { appointmentApi, appointmentError, appointmentTime } from '../../services/api/appointments'
import { AppointmentPageNavigation } from './AppointmentPageNavigation'
import { LoadState } from './LoadState'
import { useAppointmentPage } from './useAppointmentPage'

export function InterviewerAppointments() {
  const page = useAppointmentPage(appointmentApi.interviewerSlots)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function publish(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const data = new FormData(form)
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await appointmentApi.publish({
        institution_code: String(data.get('institution') ?? ''),
        starts_at_local: String(data.get('start') ?? ''),
        ends_at_local: String(data.get('end') ?? ''),
      })
      setNotice(result.status === 200 ? 'Ce créneau est déjà publié.' : 'Créneau publié.')
      form.reset()
      page.reloadFirst()
    } catch (caught) {
      setError(appointmentError(caught, 'Publication impossible. Réessayez.'))
    } finally {
      setBusy(false)
    }
  }

  return <section className="sc-panel sc-tile sc-interviewer-appointments">
    <h2>Créneaux et rendez-vous</h2>
    <form className="sc-form" onSubmit={publish}>
      <fieldset className="sc-appointment-fields" disabled={busy}>
        <legend>Publier un créneau · Heure de Tunis</legend>
        <label>Établissement
          <select name="institution" required><option value="IIT">IIT</option><option value="ISB">ISB</option></select>
        </label>
        <label>Début<input type="datetime-local" name="start" required /></label>
        <label>Fin<input type="datetime-local" name="end" required /></label>
      </fieldset>
      <div className="sc-actions"><button type="submit" className="sc-button" disabled={busy}>
        {busy ? 'Publication…' : 'Publier le créneau'}
      </button></div>
    </form>
    {error && <p role="alert" className="sc-error">{error}</p>}
    {notice && <p role="status" className="sc-success">{notice}</p>}
    <LoadState loading={page.loading} error={page.error} retry={page.retry}
      empty={page.items.length === 0 ? 'Aucun créneau publié.' : undefined}>
      <ul className="sc-simple-list">{page.items.map((slot) => <li key={slot.id}>
        <div><strong>{slot.institution_code}</strong><p>{appointmentTime(slot)}</p></div>
        {slot.appointment
          ? <div><span>Rendez-vous confirmé</span> <Link to={`/staff/dossiers/${slot.appointment.candidate_id}`}>Dossier candidat</Link> <Link to={`/staff/interview-evaluations/applications/${slot.appointment.application_id}`}>Évaluation d’entretien</Link></div>
          : <span>Sans réservation</span>}
      </li>)}</ul>
    </LoadState>
    <AppointmentPageNavigation {...page} />
  </section>
}
