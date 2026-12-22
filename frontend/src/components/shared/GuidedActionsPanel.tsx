import { useEffect, useState, type FormEvent } from 'react'
import { appointmentApi, appointmentTime, type AvailableSlot } from '../../services/api/appointments'
import { candidateApi, type Application, type ApplicationDetail, type ApplicationProfile, type GuidedProposal } from '../../services/api/candidate'
import { catalogApi, type Campaign, type ProgramSummary } from '../../services/api/catalog'
import type { GuidedStep } from '../../services/api/visitor'

type Mode = 'create' | 'update' | 'submit' | 'book'
const labels: Record<keyof Omit<ApplicationProfile, 'email'>, string> = {
  full_name: 'Nom complet', current_level: 'Niveau actuel', bac_section: 'Section du baccalauréat',
  last_diploma: 'Dernier diplôme', last_diploma_specialty: 'Spécialité du dernier diplôme',
}
const fields = Object.keys(labels) as (keyof typeof labels)[]

async function allPrograms(signal: AbortSignal): Promise<ProgramSummary[]> {
  const found: ProgramSummary[] = []
  for (;;) {
    const { data } = await catalogApi.list({ limit: 100, offset: found.length }, signal)
    found.push(...data.items)
    if (found.length >= data.total || data.items.length < 100) return found
  }
}

export function GuidedActionsPanel({ step, busy, onPropose }: Readonly<{
  step: GuidedStep | null
  busy: boolean
  onPropose: (proposal: GuidedProposal) => Promise<void>
}>) {
  const [open, setOpen] = useState(Boolean(step))
  const [mode, setMode] = useState<Mode>(step ? ({ create_draft: 'create', update_draft: 'update', submit_application: 'submit', reserve_appointment: 'book' } as Record<GuidedStep['kind'], Mode>)[step.kind] : 'create')
  const [programs, setPrograms] = useState<ProgramSummary[]>([])
  const [applications, setApplications] = useState<Application[]>([])
  const [programCode, setProgramCode] = useState(step?.program_code ?? '')
  const [year, setYear] = useState('')
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [applicationId, setApplicationId] = useState(step?.application_id ? String(step.application_id) : '')
  const [detail, setDetail] = useState<ApplicationDetail | null>(null)
  const [profile, setProfile] = useState<Partial<ApplicationProfile>>({})
  const [slots, setSlots] = useState<AvailableSlot[]>([])
  const [slotOffset, setSlotOffset] = useState(0)
  const [hasMoreSlots, setHasMoreSlots] = useState(false)
  const [slotId, setSlotId] = useState('')
  const [consent, setConsent] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    void Promise.all([allPrograms(controller.signal), candidateApi.applications(controller.signal)])
      .then(([list, response]) => { setPrograms(list); setApplications(response.data.items) })
      .catch(() => { if (!controller.signal.aborted) setError('Les choix vérifiés sont indisponibles. Réessayez plus tard.') })
    return () => controller.abort()
  }, [step])

  const selectedProgram = programs.find(({ code }) => code === programCode)
  const institution = selectedProgram?.institution ?? detail?.institution_code ?? ''
  useEffect(() => {
    if (!institution) return
    const controller = new AbortController()
    void catalogApi.campaigns(institution, controller.signal).then(({ data }) => setCampaigns(data))
      .catch(() => { if (!controller.signal.aborted) setError('Campagnes indisponibles.') })
    return () => controller.abort()
  }, [institution])

  useEffect(() => {
    if (!applicationId || mode === 'create') return
    const controller = new AbortController()
    void candidateApi.application(Number(applicationId), controller.signal).then(({ data }) => {
      setDetail(data)
      setProgramCode(data.program_code)
      setYear(data.campaign_academic_year ?? '')
      setProfile(data.profile)
    }).catch(() => { if (!controller.signal.aborted) setError('Candidature indisponible.') })
    return () => controller.abort()
  }, [applicationId, mode])

  useEffect(() => {
    if (mode !== 'book' || !applicationId) return
    const controller = new AbortController()
    void appointmentApi.available(Number(applicationId), 0, controller.signal).then(({ data }) => {
      setSlots(data.items.slice(0, 10)); setHasMoreSlots(data.items.length > 10)
    }).catch(() => { if (!controller.signal.aborted) setError('Créneaux indisponibles. Actualisez la candidature.') })
    return () => controller.abort()
  }, [applicationId, mode])

  const tunisDate = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Tunis', year: 'numeric', month: '2-digit', day: '2-digit' }).format(new Date())
  const openCampaigns = campaigns.filter((item) => item.institution === institution && item.status === 'open'
    && (!item.opens_at || item.opens_at <= tunisDate)
    && (!item.closes_at || item.closes_at >= tunisDate))
  const eligibleApplications = applications.filter((item) => mode === 'book' ? item.status === 'submitted' : item.status === 'draft')
  const profileChanges = Object.fromEntries(fields.filter((field) => (profile[field] ?? '') !== (detail?.profile[field] ?? ''))
    .map((field) => [field, profile[field]?.trim() || null]))
  const selectedSlot = slots.find((slot) => String(slot.id) === slotId)

  async function moreSlots() {
    if (!applicationId || loading || busy || !hasMoreSlots) return
    setLoading(true)
    try {
      const next = slotOffset + 10
      const { data } = await appointmentApi.available(Number(applicationId), next, new AbortController().signal)
      setSlots((current) => [...current, ...data.items.slice(0, 10)])
      setSlotOffset(next)
      setHasMoreSlots(data.items.length > 10)
    } catch { setError('Impossible de charger les autres créneaux.') } finally { setLoading(false) }
  }

  async function prepare(event: FormEvent) {
    event.preventDefault()
    if (busy || loading) return
    setError('')
    let proposal: GuidedProposal
    if (mode === 'create') {
      if (!programCode || !selectedProgram) return
      proposal = { tool_name: 'create_or_resume_draft', arguments: {
        program_code: programCode, campaign_academic_year: year || null,
      } }
    } else if (mode === 'update') {
      if (!detail || detail.status !== 'draft') return
      const changes = {
        ...(programCode !== detail.program_code ? { program_code: programCode } : {}),
        ...(year !== (detail.campaign_academic_year ?? '') ? { campaign_academic_year: year || null } : {}),
        ...(Object.keys(profileChanges).length ? { profile: profileChanges } : {}),
      }
      if (!Object.keys(changes).length) { setError('Modifiez au moins un champ avant de préparer la confirmation.'); return }
      proposal = { tool_name: 'update_application_draft', arguments: { application_id: detail.id, ...changes } }
    } else if (mode === 'submit') {
      if (!detail || detail.status !== 'draft' || !consent) return
      proposal = { tool_name: 'submit_application', arguments: { application_id: detail.id, consent: true } }
    } else {
      if (!applicationId || !selectedSlot) return
      proposal = { tool_name: 'reserve_appointment', arguments: {
        application_id: Number(applicationId), slot_id: selectedSlot.id,
      } }
    }
    try { await onPropose(proposal); setConsent(false); setOpen(false) }
    catch { setError('La proposition a échoué. Vérifiez les choix et actualisez la conversation.') }
  }

  return <section className="sc-guided-panel" aria-label="Démarches guidées">
    <button type="button" className="sc-button secondary" aria-expanded={open} onClick={() => setOpen((value) => !value)}>
      {open ? 'Masquer les démarches' : 'Ouvrir les démarches guidées'}
    </button>
    {open && <form className="sc-form" onSubmit={(event) => void prepare(event)}>
      <p className="sc-hint">Les informations saisies ici sont envoyées au service de confirmation, sans être transmises à l’assistant IA.</p>
      <label>Étape
        <select value={mode} disabled={busy} onChange={(event) => {
          setMode(event.target.value as Mode); setApplicationId(''); setDetail(null); setSlots([]); setSlotId('');
          setSlotOffset(0); setYear(''); setConsent(false); setError('')
        }}>
          <option value="create">Créer ou reprendre un brouillon</option>
          <option value="update">Modifier un brouillon</option>
          <option value="submit">Soumettre une candidature</option>
          <option value="book">Réserver un rendez-vous</option>
        </select>
      </label>
      {mode === 'create' ? <>
        <label>Formation vérifiée
          <select value={programCode} required disabled={busy || !programs.length} onChange={(event) => {
            setProgramCode(event.target.value); setYear('')
          }}>
            <option value="">Choisir une formation</option>
            {programs.map((item) => <option value={item.code} key={item.code}>{item.name} · {item.institution}</option>)}
          </select>
        </label>
      </> : <label>Candidature
        <select value={applicationId} required disabled={busy} onChange={(event) => {
          setApplicationId(event.target.value); setError('')
          setDetail(null); setSlots([]); setSlotId(''); setSlotOffset(0)
        }}>
          <option value="">Choisir une candidature</option>
          {eligibleApplications.map((item) => <option key={item.id} value={item.id}>{item.program_name} · {item.institution_code} · #{item.id}</option>)}
        </select>
      </label>}
      {(mode === 'create' || mode === 'update') && institution && <label>Campagne de candidature
        <select value={year} disabled={busy} onChange={(event) => setYear(event.target.value)}>
          <option value="">Sans campagne pour le moment</option>
          {year && !openCampaigns.some((item) => item.academic_year === year) &&
            <option value={year}>{year} · non ouverte actuellement</option>}
          {openCampaigns.map((item) => <option key={item.academic_year} value={item.academic_year}>{item.academic_year} · ouverte</option>)}
        </select>
      </label>}
      {mode === 'update' && detail && <>
        <label>Formation vérifiée
          <select value={programCode} disabled={busy} onChange={(event) => { setProgramCode(event.target.value); setYear('') }}>
            {programs.map((item) => <option key={item.code} value={item.code}>{item.name} · {item.institution}</option>)}
          </select>
        </label>
        <label>E-mail du compte<input type="email" readOnly value={detail.profile.email} /></label>
        {fields.map((field) => <label key={field}>{labels[field]}
          <input value={profile[field] ?? ''} maxLength={200} disabled={busy}
            onChange={(event) => setProfile((current) => ({ ...current, [field]: event.target.value }))} />
        </label>)}
      </>}
      {mode === 'submit' && detail && <>
        <p>{detail.program_name} · {detail.institution_code} · {detail.campaign_academic_year || 'Sans campagne'}</p>
        {detail.submission_issues.length > 0 && <p className="sc-error" role="alert">
          Informations à compléter : {detail.submission_issues.map((issue) => issue.field).join(', ')}.
        </p>}
        <label className="sc-check"><input type="checkbox" checked={consent} disabled={busy}
          onChange={(event) => setConsent(event.target.checked)} />
          J’accepte l’utilisation de mes informations pour le traitement de cette préinscription.
        </label>
      </>}
      {mode === 'book' && applicationId && <>
        {slots.length === 0 && <p>Aucun créneau disponible actuellement.</p>}
        <fieldset disabled={busy} className="sc-appointment-options"><legend>Choisir un créneau exact · heure de Tunis</legend>
          {slots.map((slot) => <label className="sc-check" key={slot.id}>
            <input type="radio" name="guided-slot" checked={String(slot.id) === slotId}
              onChange={() => setSlotId(String(slot.id))} />
            {slot.institution_code} · {appointmentTime(slot)}
          </label>)}
        </fieldset>
        {hasMoreSlots && <button type="button" className="sc-button secondary" disabled={loading || busy}
          onClick={() => void moreSlots()}>{loading ? 'Chargement…' : 'Afficher plus de créneaux'}</button>}
      </>}
      {error && <p className="sc-error" role="alert">{error}</p>}
      <button type="submit" className="sc-button" disabled={busy || loading ||
        (mode === 'create' && !selectedProgram) ||
        (mode === 'update' && !detail) ||
        (mode === 'submit' && (!detail || !consent || detail.submission_issues.length > 0)) ||
        (mode === 'book' && !selectedSlot)}>
        {busy ? 'Préparation…' : 'Présenter le récapitulatif'}
      </button>
    </form>}
  </section>
}
