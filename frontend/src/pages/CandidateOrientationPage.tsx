import { useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { CandidateShell } from '../components/shared/CandidateShell'
import { apiClient } from '../services/api/client'
import { candidateProgramPath } from '../lib/candidate-journey'

type Recommendation = { program_code: string; name: string; institution: string; admission: string; reasons: string[]; selection_steps: string[] }
type Result = { status: string; message: string; questions: string[]; data: { recommendations: Recommendation[] } | null; sources: { label: string; program_code: string; url: string | null }[] }
const levels = { terminale: 'Terminale', bac: 'Baccalauréat obtenu', prepa: 'Prépa terminée', licence: 'Licence', master: 'Master', autre: 'Autre diplôme' }

export default function CandidateOrientationPage() {
  const [profile, setProfile] = useState<Record<string, string>>({})
  const [result, setResult] = useState<Result | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const resultHeading = useRef<HTMLHeadingElement>(null)
  useLayoutEffect(() => {
    if (result) resultHeading.current?.focus()
  }, [result])
  function field(key: string, label: string, maxLength: number) {
    return <label>{label}<input maxLength={maxLength} value={profile[key] ?? ''} onChange={(e) => setProfile({ ...profile, [key]: e.target.value })} /></label>
  }
  async function submit(e: FormEvent) {
    e.preventDefault(); setBusy(true); setError(''); setResult(null)
    try { const { data } = await apiClient.postAuthenticated<Result>('/api/v1/candidates/me/orientation', { profile: Object.fromEntries(Object.entries(profile).filter(([, value]) => value)), max_results: 5 }); setResult(data) }
    catch { setError('Orientation indisponible. Vérifiez vos informations ou réessayez plus tard.') }
    finally { setBusy(false) }
  }
  return <CandidateShell><p className="sc-eyebrow">Mon orientation</p><h1>Trouver un parcours adapté</h1><p>Indiquez votre parcours et vos objectifs. Les recommandations sont indicatives et ne constituent pas une décision d’admission.</p>
    <form className="sc-panel sc-form" onSubmit={submit}><label>Niveau ou diplôme actuel<select value={profile.current_level ?? ''} onChange={(e) => setProfile({ ...profile, current_level: e.target.value, bac_section: '', prepa_track: '', licence_specialty: '' })}><option value="">À préciser</option>{Object.entries(levels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
      {['bac', 'terminale'].includes(profile.current_level) && field('bac_section', 'Section du baccalauréat', 80)}
      {profile.current_level === 'prepa' && field('prepa_track', 'Filière préparatoire', 20)}
      {profile.current_level === 'licence' && field('licence_specialty', 'Spécialité de licence', 120)}
      {profile.current_level === 'autre' && <p>Ce parcours nécessite une précision auprès du service des admissions. Aucun diplôme équivalent n’est supposé automatiquement.</p>}
      {field('field_of_interest', 'Domaines qui vous intéressent', 200)}{field('goals', 'Objectifs professionnels ou d’études', 500)}
      <label>Établissement souhaité<select value={profile.institution ?? ''} onChange={(e) => setProfile({ ...profile, institution: e.target.value })}><option value="">IIT et ISB</option><option>IIT</option><option>ISB</option></select></label>
      <button className="sc-button" disabled={busy}>{busy ? 'Recherche…' : 'Recevoir mes recommandations'}</button>{error && <p role="alert" className="sc-error">{error}</p>}</form>
    {result && <section aria-live="polite"><h2 ref={resultHeading} tabIndex={-1} style={{ scrollMarginTop: 160 }}>{result.status === 'clarification_needed' ? 'Précisions nécessaires' : 'Résultats de l’orientation'}</h2><p>{result.message}</p>{result.questions?.length > 0 && <ul>{result.questions.map((q) => <li key={q}>{q}</li>)}</ul>}
      {result.data?.recommendations?.map((item) => <article className="sc-panel" key={item.program_code}><p className="sc-eyebrow">{item.institution} · {item.admission === 'listed' ? 'Parcours référencé' : 'Conditions à confirmer'}</p><h3>{item.name}</h3><ul>{item.reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>{result.sources.filter((s) => s.program_code === item.program_code && /^https?:\/\//i.test(s.url ?? '')).map((source) => <p key={source.url}><a href={source.url!} target="_blank" rel="noreferrer">{source.label}</a></p>)}<div className="sc-actions"><Link className="sc-button secondary" to={`/programs/${encodeURIComponent(item.program_code)}`}>Consulter la formation</Link><Link className="sc-button" to={candidateProgramPath(item.program_code)}>Préparer une préinscription</Link></div></article>)}</section>}
  </CandidateShell>
}
