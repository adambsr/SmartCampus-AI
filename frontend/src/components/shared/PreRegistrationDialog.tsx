import { useEffect, useLayoutEffect, useState, type FormEvent } from 'react'
import { ApiError } from '../../services/api/api-error'
import { applicationStatusLabel, candidateApi, type ApplicationDetail, type ApplicationProfile } from '../../services/api/candidate'
import { catalogApi, type Campaign, type ProgramSummary } from '../../services/api/catalog'
import type { ApiErrorDetail } from '../../services/api/types'
import { LoadState } from './LoadState'
import { Modal } from './Modal'

const profileLabels = {
  full_name: 'Nom complet',
  current_level: 'Niveau d’études actuel',
  bac_section: 'Section du baccalauréat',
  last_diploma: 'Dernier diplôme',
  last_diploma_specialty: 'Spécialité du dernier diplôme',
} satisfies Record<Exclude<keyof ApplicationProfile, 'email'>, string>
type ProfileField = keyof typeof profileLabels
const profileFields = Object.keys(profileLabels) as ProfileField[]

const campaignStatuses: Record<string, string> = { planned: 'prévue', open: 'ouverte', closed: 'fermée' }
const issueLabels: Record<string, string> = {
  required: 'Ce champ est requis pour soumettre la demande.',
  invalid_email: 'L’adresse e-mail du compte est invalide.',
  program_unavailable: 'Choisissez une formation disponible.',
  campaign_required: 'Choisissez une campagne pour soumettre la demande.',
  campaign_unavailable: 'La campagne sélectionnée ne reçoit pas de demandes actuellement.',
  invalid_campaign: 'Cette campagne ne correspond pas à l’établissement de la formation.',
  consent_required: 'Votre consentement est requis pour transmettre la demande.',
}
const dateLabel = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Africa/Tunis', dateStyle: 'medium' })
const dateTimeLabel = new Intl.DateTimeFormat('fr-FR', { timeZone: 'Africa/Tunis', dateStyle: 'medium', timeStyle: 'short' })

function campaignLabel(campaign: Campaign) {
  const dates = [
    campaign.opens_at && `du ${dateLabel.format(new Date(campaign.opens_at))}`,
    campaign.closes_at && `au ${dateLabel.format(new Date(campaign.closes_at))}`,
  ].filter(Boolean).join(' ')
  return [campaign.academic_year, campaignStatuses[campaign.status] ?? campaign.status, dates].filter(Boolean).join(' · ')
}

async function loadPrograms(signal: AbortSignal) {
  const limit = 100
  const programs: ProgramSummary[] = []
  for (;;) {
    const { data } = await catalogApi.list({ limit, offset: programs.length }, signal)
    programs.push(...data.items)
    if (programs.length >= data.total || data.items.length < limit) return programs
  }
}

type DialogProps = Readonly<{ id: number | null; initialProgramCode?: string; close: () => void; onSaved: () => void }>

export default function PreRegistrationDialog({ id, initialProgramCode, close, onSaved }: DialogProps) {
  const [detail, setDetail] = useState<ApplicationDetail | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (id === null) return
    const controller = new AbortController()
    candidateApi.application(id, controller.signal).then(({ data }) => setDetail(data)).catch((caught: unknown) => {
      if (!controller.signal.aborted) setError(caught instanceof Error ? caught.message : 'Dossier indisponible.')
    })
    return () => controller.abort()
  }, [id, attempt])

  return <Modal title={id === null ? 'Nouvelle préinscription' : 'Préinscription'} close={() => { if (!busy) close() }}>
    <LoadState loading={id !== null && !detail && !error} error={error} retry={() => {
      setError('')
      setAttempt((value) => value + 1)
    }}>
      <ApplicationEditor initial={detail} initialProgramCode={initialProgramCode} busy={busy} setBusy={setBusy} onSaved={onSaved} />
    </LoadState>
  </Modal>
}

function ApplicationEditor({ initial, initialProgramCode, busy, setBusy, onSaved }: Readonly<{
  initial: ApplicationDetail | null
  initialProgramCode?: string
  busy: boolean
  setBusy: (busy: boolean) => void
  onSaved: () => void
}>) {
  const [application, setApplication] = useState(initial)
  const [programCode, setProgramCode] = useState(initial?.program_code ?? initialProgramCode ?? '')
  const [year, setYear] = useState(initial?.campaign_academic_year ?? '')
  const [profile, setProfile] = useState<Partial<ApplicationProfile>>(initial?.profile ?? {})
  const [programs, setPrograms] = useState<ProgramSummary[] | null>(null)
  const [campaigns, setCampaigns] = useState<{ institution: string; items: Campaign[] } | null>(null)
  const [catalogError, setCatalogError] = useState('')
  const [campaignError, setCampaignError] = useState('')
  const [catalogAttempt, setCatalogAttempt] = useState(0)
  const [campaignAttempt, setCampaignAttempt] = useState(0)
  const [consent, setConsent] = useState(false)
  const [reviewing, setReviewing] = useState(false)
  const [error, setError] = useState('')
  const [issues, setIssues] = useState<ApiErrorDetail[]>([])
  const [notice, setNotice] = useState('')
  useLayoutEffect(() => {
    const modal = document.querySelector<HTMLElement>('.sc-modal')
    modal?.scrollTo({ top: 0 })
    if (reviewing) modal?.querySelector<HTMLElement>('#application-review-title')?.focus()
  }, [reviewing])
  const editable = !application || application.status === 'draft'
  const program = programs?.find(({ code }) => code === programCode)
  const institution = program?.institution || (application?.program_code === programCode ? application.institution_code : '')

  useEffect(() => {
    if (!editable) return
    const controller = new AbortController()
    loadPrograms(controller.signal).then(setPrograms).catch(() => {
      if (!controller.signal.aborted) setCatalogError('Le catalogue des formations est indisponible.')
    })
    return () => controller.abort()
  }, [editable, catalogAttempt])

  useEffect(() => {
    if (!editable || !institution) return
    const controller = new AbortController()
    catalogApi.campaigns(institution, controller.signal).then(({ data }) => {
      setCampaigns({ institution, items: data })
    }).catch(() => {
      if (!controller.signal.aborted) setCampaignError('Les campagnes sont indisponibles.')
    })
    return () => controller.abort()
  }, [editable, institution, campaignAttempt])

  const profileChanges = Object.fromEntries(profileFields
    .filter((field) => (profile[field] ?? '') !== (application?.profile[field] ?? ''))
    .map((field) => [field, profile[field]?.trim() || null]))
  const programChanged = programCode !== (application?.program_code ?? '')
  const yearChanged = year !== (application?.campaign_academic_year ?? '')
  const dirty = programChanged || yearChanged || Object.keys(profileChanges).length > 0
  const availableCampaigns = campaigns?.institution === institution ? campaigns.items : []

  function resetFeedback() {
    setConsent(false)
    setReviewing(false)
    setError('')
    setIssues([])
    setNotice('')
  }

  function fieldIssue(field: string) {
    const activeIssue = issues.find((issue) => issue.field?.replace(/^body\./, '') === field)
    const stale =
      (field === 'program_code' && programChanged) ||
      (field === 'campaign_academic_year' && (programChanged || yearChanged)) ||
      (field.startsWith('profile.') && field.slice('profile.'.length) in profileChanges)
    const savedIssue = !stale && application?.submission_issues.find((issue) => issue.field === field)
    const reason = activeIssue?.reason || (savedIssue && savedIssue.reason)
    return reason ? (issueLabels[reason] ?? reason) : ''
  }

  function applyResult(data: ApplicationDetail) {
    setApplication(data)
    setReviewing(false)
    setProgramCode(data.program_code)
    setYear(data.campaign_academic_year ?? '')
    setProfile(data.profile)
    onSaved()
  }

  function showError(caught: unknown) {
    if (caught instanceof ApiError) {
      setIssues(caught.details)
      if (caught.code === 'APPLICATION_SELECTION_EXISTS') {
        setError('Une candidature existe déjà pour cette formation et cette campagne.')
      } else if (caught.code === 'APPLICATION_NOT_EDITABLE') {
        setError('Le dossier a changé. Fermez cette fenêtre et rouvrez la candidature.')
        onSaved()
      } else if (caught.code === 'APPLICATION_VALIDATION_FAILED' || caught.code === 'VALIDATION_ERROR' || caught.code === 'INVALID_CAMPAIGN') {
        setError('Vérifiez les champs indiqués.')
      } else if (caught.code === 'PROGRAM_NOT_FOUND') {
        setError('Cette formation n’est plus disponible. Choisissez une autre formation.')
      } else if (caught.code === 'APPLICATION_CONFLICT') {
        setError('Le dossier a changé. Actualisez la candidature avant de réessayer.')
      } else {
        setError('Enregistrement impossible. Réessayez après avoir actualisé la candidature.')
      }
    } else {
      setError('Enregistrement impossible. Réessayez.')
    }
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !programCode) return
    resetFeedback()
    setBusy(true)
    try {
      const response = application
        ? await candidateApi.saveApplication(application.id, {
          ...(programChanged ? { program_code: programCode } : {}),
          ...(yearChanged ? { campaign_academic_year: year || null } : {}),
          profile: profileChanges,
        })
        : await candidateApi.createApplication({ program_code: programCode, campaign_academic_year: year || null })
      applyResult(response.data)
      if (response.data.status === 'draft') setNotice('Brouillon enregistré.')
    } catch (caught) {
      showError(caught)
    } finally {
      setBusy(false)
    }
  }

  async function submit() {
    if (!application || busy || dirty || !reviewing || !consent) return
    setError('')
    setIssues([])
    setBusy(true)
    try {
      const { data } = await candidateApi.submitApplication(application.id)
      applyResult(data)
      setConsent(false)
    } catch (caught) {
      setReviewing(false)
      showError(caught)
    } finally {
      setBusy(false)
    }
  }

  async function showReview() {
    if (!application || busy || dirty) return
    setError('')
    setBusy(true)
    try {
      const { data } = await candidateApi.application(application.id)
      applyResult(data)
      if (data.status !== 'draft') {
        setError('Ce dossier a changé. Actualisez la candidature avant de poursuivre.')
      } else if (data.submission_issues.length > 0) {
        setError('Complétez les champs indiqués avant de soumettre la demande.')
      } else {
        setReviewing(true)
      }
    } catch (caught) {
      showError(caught)
    } finally {
      setBusy(false)
    }
  }

  if (!editable && application) {
    return <dl className="sc-facts">
      <div><dt>Formation</dt><dd>{application.program_name}</dd></div>
      <div><dt>État</dt><dd role="status">{applicationStatusLabel(application.status)}</dd></div>
      {application.campaign_academic_year && <div><dt>Campagne</dt><dd>{application.campaign_academic_year}</dd></div>}
      {application.submitted_at && <div><dt>Date de soumission</dt><dd>{dateTimeLabel.format(new Date(application.submitted_at))}</dd></div>}
    </dl>
  }

  if (reviewing && application) return <section className="sc-pre-registration-review">
    <h3 id="application-review-title" tabIndex={-1}>Récapitulatif avant soumission</h3>
    <dl className="sc-facts">
      <div><dt>Formation</dt><dd>{application.program_name} · {application.institution_code}</dd></div>
      <div><dt>Campagne</dt><dd>{application.campaign_academic_year || 'Aucune campagne configurée'}</dd></div>
      <div><dt>Nom complet</dt><dd>{application.profile.full_name}</dd></div>
      <div><dt>E-mail du compte</dt><dd>{application.profile.email}</dd></div>
      <div><dt>Niveau d’études actuel</dt><dd>{application.profile.current_level}</dd></div>
      {application.profile.bac_section && <div><dt>Section du baccalauréat</dt><dd>{application.profile.bac_section}</dd></div>}
      {application.profile.last_diploma && <div><dt>Dernier diplôme</dt><dd>{application.profile.last_diploma}</dd></div>}
      {application.profile.last_diploma_specialty && <div><dt>Spécialité du diplôme</dt><dd>{application.profile.last_diploma_specialty}</dd></div>}
    </dl>
    <label className="sc-check"><input type="checkbox" checked={consent} disabled={busy} onChange={(event) => setConsent(event.target.checked)} /> J’accepte l’utilisation de mes informations pour le traitement de cette demande de préinscription.</label>
    {error && <p className="sc-error" role="alert">{error}</p>}
    <div className="sc-actions"><button type="button" className="sc-button secondary" disabled={busy} onClick={() => { setConsent(false); setReviewing(false) }}>Retour au formulaire</button><button type="button" className="sc-button" disabled={busy || !consent} onClick={submit}>{busy ? 'Soumission…' : 'Confirmer et soumettre'}</button></div>
  </section>

  const guidance = application?.eligibility_guidance
  return <form className="sc-form sc-pre-registration" onSubmit={save}>
    <LoadState loading={!programs && !catalogError} error={catalogError} retry={() => {
      setCatalogError('')
      setCatalogAttempt((value) => value + 1)
    }} />
    <label>Formation
      <select value={programCode} disabled={busy || !programs} required aria-invalid={Boolean(fieldIssue('program_code'))} aria-describedby="application-program-feedback" onChange={(event) => {
        const next = event.target.value
        const nextInstitution = programs?.find(({ code }) => code === next)?.institution ?? ''
        if (nextInstitution !== institution) {
          setYear('')
          setCampaigns(null)
          setCampaignError('')
        }
        setProgramCode(next)
        resetFeedback()
      }}>
        <option value="">Choisir une formation</option>
        {application && !programs?.some(({ code }) => code === application.program_code) &&
          <option value={application.program_code}>{application.program_name} · {application.institution_code}</option>}
        {programs?.map(({ code, name, institution }) => <option key={code} value={code}>{name} · {institution}</option>)}
      </select>
      <span id="application-program-feedback" className="sc-error">{fieldIssue('program_code')}</span>
    </label>
    {institution && <>
      <LoadState loading={campaigns?.institution !== institution && !campaignError} error={campaignError} retry={() => {
        setCampaignError('')
        setCampaignAttempt((value) => value + 1)
      }} />
      <label>Campagne
        <select value={year} disabled={busy || campaigns?.institution !== institution || availableCampaigns.length === 0}
          aria-invalid={Boolean(fieldIssue('campaign_academic_year'))} aria-describedby="application-campaign-feedback"
          onChange={(event) => { setYear(event.target.value); resetFeedback() }}>
          <option value="">{campaigns?.institution === institution && availableCampaigns.length === 0 ? 'Aucune campagne configurée' : 'Sans campagne pour le moment'}</option>
          {year && !availableCampaigns.some(({ academic_year }) => academic_year === year) && <option value={year}>{year}</option>}
          {availableCampaigns.map((campaign) => <option key={campaign.academic_year} value={campaign.academic_year}>{campaignLabel(campaign)}</option>)}
        </select>
        <span id="application-campaign-feedback" className="sc-error">{fieldIssue('campaign_academic_year')}</span>
      </label>
    </>}
    {application && <>
      <label>E-mail du compte
        <input type="email" value={profile.email ?? ''} readOnly aria-describedby="application-email-feedback" />
        <span id="application-email-feedback" className="sc-error">{fieldIssue('profile.email')}</span>
      </label>
      {profileFields.map((field) => <label key={field}>{profileLabels[field]}
        <input value={profile[field] ?? ''} disabled={busy} maxLength={200}
          aria-invalid={Boolean(fieldIssue(`profile.${field}`))} aria-describedby={`application-${field}-feedback`}
          onChange={(event) => {
            setProfile({ ...profile, [field]: event.target.value })
            resetFeedback()
          }} />
        <span id={`application-${field}-feedback`} className="sc-error">{fieldIssue(`profile.${field}`)}</span>
      </label>)}
      {!dirty && guidance && <aside className="sc-application-guidance">
        <strong>Conditions publiées</strong>
        <p>Niveau d’entrée indiqué · {guidance.entry_level}</p>
        {guidance.comparisons.length > 0 && <ul>
          {guidance.comparisons.map(({ field, result }) => <li key={field}>
            {profileLabels[field.replace('profile.', '') as ProfileField]} · {result === 'listed' ? 'Valeur listée' : 'Valeur absente de la liste publiée'}
          </li>)}
        </ul>}
        {guidance.comparisons.length === 0 && <p>Aucune comparaison disponible pour les informations renseignées.</p>}
        {/^https?:\/\//i.test(guidance.source_url) && <a href={guidance.source_url} target="_blank" rel="noreferrer">Consulter la source officielle</a>}
      </aside>}
      {!dirty && !guidance && <p>Aucune condition publiée disponible pour la comparaison.</p>}
    </>}
    {error && <p className="sc-error" role="alert">{error}</p>}
    {notice && <p className="sc-success" role="status">{notice}</p>}
    <div className="sc-actions">
      <button type="submit" className={application ? 'sc-button secondary' : 'sc-button'} disabled={busy || !programCode || !dirty}>Enregistrer le brouillon</button>
      {application && <button type="button" className="sc-button" disabled={busy || dirty} onClick={showReview}>Voir le récapitulatif</button>}
    </div>
  </form>
}
