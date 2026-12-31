import { useEffect, useState } from 'react'
import { ArrowRight } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { LoadState } from '../components/shared/LoadState'
import { Modal } from '../components/shared/Modal'
import { BookingDialog, CandidateAppointments } from '../components/shared/CandidateAppointments'
import { CandidateEquivalences } from '../components/shared/CandidateEquivalences'
import PreRegistrationDialog from '../components/shared/PreRegistrationDialog'
import { useAuth } from '../components/shared/AuthContext'
import { applicationStatusLabel, candidateApi, type Application, type ConversationSummary } from '../services/api/candidate'
import { clearGuest, linkGuestSession, pendingGuest, validateGuestSession } from '../services/api/visitor'
import type { CandidateDossier } from '../services/api/staff'
import { appointmentTime, type Appointment } from '../services/api/appointments'
import { ApiError } from '../services/api/api-error'

type Part<T> = { data: T | null; loading: boolean; error: string }
const pending = <T,>(): Part<T> => ({ data: null, loading: true, error: '' })
export default function CandidateDashboardPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const { account } = useAuth()
  const [profile, setProfile] = useState<Part<CandidateDossier>>(pending)
  const [applications, setApplications] = useState<Part<Application[]>>(pending)
  const [conversations, setConversations] = useState<Part<ConversationSummary[]>>(pending)
  const [guest, setGuest] = useState(pendingGuest())
  const [showConsent, setShowConsent] = useState(Boolean(pendingGuest()?.conversation_id))
  const [consent, setConsent] = useState(false)
  const [transferring, setTransferring] = useState(false)
  const [transferError, setTransferError] = useState('')
  const [transferNotice, setTransferNotice] = useState('')
  const [refresh, setRefresh] = useState(0)
  const requestedApplication = Number(searchParams.get('application'))
  const requestedProgram = searchParams.get('program')
  const [registration, setRegistration] = useState<{ id: number | null; programCode?: string } | null>(
    Number.isSafeInteger(requestedApplication) && requestedApplication > 0 ? { id: requestedApplication }
      : requestedProgram && /^[A-Za-z0-9-]{1,80}$/.test(requestedProgram) ? { id: null, programCode: requestedProgram } : null,
  )
  const [booking, setBooking] = useState<Application | null>(null)
  const [bookingReceipt, setBookingReceipt] = useState<Appointment | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    candidateApi.profile(controller.signal).then(({ data }) => setProfile({ data, loading: false, error: '' })).catch((e: unknown) => { if (!controller.signal.aborted) setProfile({ data: null, loading: false, error: e instanceof Error ? e.message : 'Profil indisponible.' }) })
    candidateApi.applications(controller.signal).then(({ data }) => setApplications({ data: data.items, loading: false, error: '' })).catch((e: unknown) => { if (!controller.signal.aborted) setApplications({ data: null, loading: false, error: e instanceof Error ? e.message : 'Candidatures indisponibles.' }) })
    candidateApi.conversations(controller.signal).then(({ data }) => setConversations({ data: data.items, loading: false, error: '' })).catch((e: unknown) => { if (!controller.signal.aborted) setConversations({ data: null, loading: false, error: e instanceof Error ? e.message : 'Conversations indisponibles.' }) })
    return () => controller.abort()
  }, [refresh])
  useEffect(() => {
    if (!guest?.conversation_id) return
    validateGuestSession().catch(() => { clearGuest(); setGuest(null); setShowConsent(false) })
  }, [guest?.conversation_id])
  async function transfer() {
    if (!guest || !consent) return
    setTransferring(true); setTransferError('')
    try {
      await linkGuestSession()
      setGuest(null); setShowConsent(false); setConsent(false)
      setTransferNotice('Vos conversations visiteur ont été transférées.')
      setRefresh((n) => n + 1)
    } catch (caught) {
      try {
        const { data } = await candidateApi.conversations()
        if (data.items.some((item) => item.visitor_session_id === guest.id)) {
          clearGuest(); setGuest(null); setShowConsent(false); setConversations({ data: data.items, loading: false, error: '' }); setTransferNotice('Vos conversations visiteur ont été transférées.'); return
        }
      } catch { /* retain the transfer error */ }
      setTransferError(caught instanceof ApiError && ['VISITOR_SESSION_EXPIRED', 'INVALID_VISITOR_REFRESH_TOKEN', 'INVALID_VISITOR_SESSION_TOKEN'].includes(caught.code)
        ? 'La session visiteur a expiré. Le transfert de cette conversation est impossible.'
        : caught instanceof ApiError && caught.code === 'VISITOR_SESSION_OWNERSHIP_MISMATCH'
          ? 'La propriété de cette session visiteur n’a pas pu être vérifiée.'
          : 'Transfert impossible. Réessayez après avoir vérifié votre session visiteur.')
    } finally { setTransferring(false) }
  }
  return <CandidateShell><p className="sc-eyebrow">Espace candidat</p><h1>Bonjour, {profile.data?.full_name || account?.full_name}</h1><p className="sc-page-intro">Consultez votre profil, vos candidatures et les conversations associées à votre compte.</p>{transferNotice && <p className="sc-success" role="status">{transferNotice}</p>}
    <div className="sc-candidate-grid"><section className="sc-panel"><h2>Mon profil</h2><LoadState loading={profile.loading} error={profile.error} retry={() => setRefresh((n) => n + 1)}>{profile.data && <dl className="sc-facts"><div><dt>Nom</dt><dd>{profile.data.full_name}</dd></div><div><dt>E-mail</dt><dd>{profile.data.email}</dd></div><div><dt>Niveau actuel</dt><dd>{profile.data.current_level || 'Non renseigné'}</dd></div><div><dt>Langue préférée</dt><dd>{profile.data.preferred_language}</dd></div></dl>}</LoadState></section>
      <section className="sc-panel">
        <div className="sc-title-row sc-application-heading">
          <h2>Mes candidatures</h2>
          <button type="button" className="sc-button" onClick={() => setRegistration({ id: null })}>Nouvelle préinscription</button>
        </div>
        <LoadState loading={applications.loading} error={applications.error} empty={applications.data?.length === 0 ? 'Aucune candidature enregistrée.' : undefined} retry={() => setRefresh((n) => n + 1)}>
          <ul className="sc-simple-list">{applications.data?.map((item) => <li key={item.id} className="sc-application-row">
            <div><strong>{item.program_name}</strong><span>{item.institution_code} · {applicationStatusLabel(item.status)}</span></div>
            <div className="sc-application-actions">
              <button type="button" className="sc-button secondary" onClick={() => setRegistration({ id: item.id })}>
                {item.status === 'draft' ? 'Reprendre le brouillon' : 'Voir la candidature'}
              </button>
              {item.status === 'submitted' && <button type="button" className="sc-button" onClick={() => setBooking(item)}>
                Prendre rendez-vous
              </button>}
              {item.status === 'interview_scheduled' && <Link className="sc-button" to={`/candidate/interviews/${item.id}`}>
                Passer ou reprendre l’entretien
              </Link>}
            </div>
          </li>)}</ul>
        </LoadState>
      </section></div>
    {bookingReceipt && <p className="sc-success" role="status">Rendez-vous n° {bookingReceipt.id} confirmé pour la candidature n° {bookingReceipt.application_id} : {appointmentTime(bookingReceipt)} (heure de Tunis).</p>}
    <p><Link className="sc-button secondary" to="/candidate/orientation">Trouver une formation adapt?e ? mon profil</Link></p><div id="my-appointments"><CandidateAppointments refresh={refresh} /></div>
    <CandidateEquivalences />
    <section className="sc-panel sc-candidate-conversations"><div className="sc-title-row"><h2>Mes conversations</h2>{guest?.conversation_id && <button className="sc-button secondary" onClick={() => setShowConsent(true)}>Conserver ma session visiteur</button>}</div><LoadState loading={conversations.loading} error={conversations.error} empty={conversations.data?.length === 0 ? 'Aucune conversation associée.' : undefined} retry={() => setRefresh((n) => n + 1)}><ul className="sc-simple-list">{conversations.data?.map((item) => <li key={item.id}><span>Conversation du {new Date(item.created_at).toLocaleString('fr-FR')}</span><Link to={`/candidate/conversations/${item.id}`}>Ouvrir <ArrowRight size={17} /></Link></li>)}</ul></LoadState></section>
    {showConsent && guest?.conversation_id && <Modal title="Conserver vos conversations" close={() => setShowConsent(false)}><p>Toutes les conversations de cette session visiteur seront liées à votre compte. L’accès visiteur à cette session prendra fin.</p><label className="sc-check"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} /> J’accepte le transfert de toute cette session.</label>{transferError && <p className="sc-error" role="alert">{transferError}</p>}<div className="sc-actions"><button type="button" className="sc-button" disabled={!consent || transferring} onClick={transfer}>{transferring ? 'Transfert…' : 'Transférer'}</button><button type="button" className="sc-button secondary" onClick={() => setShowConsent(false)}>Pas maintenant</button></div></Modal>}
    {registration && !showConsent && <PreRegistrationDialog
      key={registration.id ?? 'new'}
      id={registration.id}
      initialProgramCode={registration.programCode}
      close={() => { setRegistration(null); if (searchParams.has('application') || searchParams.has('program')) setSearchParams({}) }}
      onSaved={() => setRefresh((value) => value + 1)}
    />}
    {booking && !showConsent && <BookingDialog application={booking} close={() => setBooking(null)} onChanged={() => setRefresh((value) => value + 1)} onBooked={(receipt) => {
      setBooking(null)
      setBookingReceipt(receipt)
      setRefresh((value) => value + 1)
    }} />}
  </CandidateShell>
}
