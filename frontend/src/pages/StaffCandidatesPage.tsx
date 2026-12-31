import { useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { LoadState } from '../components/shared/LoadState'
import { apiClient } from '../services/api/client'
import { managementError } from '../services/api/management'
import { applicationStatusLabel } from '../services/api/candidate'

type Candidate = { id: number; full_name: string; email: string; current_level: string | null; application_count: number; latest_application_id: number | null; latest_application_status: string | null; next_appointment: string | null }
const statuses = ['draft', 'submitted', 'qcm_pending', 'interview_scheduled', 'accepted', 'waitlisted', 'rejected', 'enrolled', 'abandoned']
export default function StaffCandidatesPage() {
  const [items, setItems] = useState<Candidate[]>([]); const [total, setTotal] = useState(0); const [query, setQuery] = useState(''); const [offset, setOffset] = useState(0)
  const [loading, setLoading] = useState(true); const [error, setError] = useState(''); const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    apiClient.getAuthenticated<{ total: number; items: Candidate[] }>(`/api/v1/staff/candidates?${query}&limit=20&offset=${offset}`, controller.signal).then(({ data }) => { setItems(data.items); setTotal(data.total) }).catch((e) => { if (!controller.signal.aborted) setError(managementError(e)) }).finally(() => { if (!controller.signal.aborted) setLoading(false) })
    return () => controller.abort()
  }, [query, offset, attempt])
  function filter(e: FormEvent<HTMLFormElement>) { e.preventDefault(); setQuery(new URLSearchParams([...new FormData(e.currentTarget).entries()].filter(([, value]) => Boolean(value)) as [string, string][]).toString()); setOffset(0); setError(''); setLoading(true); setAttempt((n) => n + 1) }
  return <StaffShell><p className="sc-eyebrow">Suivi des candidats</p><h1>Dossiers et démarches</h1><p>Les résultats et chaque activité sont limités aux dossiers autorisés pour votre rôle.</p><form className="sc-panel sc-filter-grid" onSubmit={filter}><label>Nom, e-mail ou identifiant<input name="q" maxLength={120} /></label><label>Établissement<select name="institution"><option value="">Tous</option><option>IIT</option><option>ISB</option></select></label><label>Code de formation<input name="program_code" maxLength={40} /></label><label>État de candidature<select name="application_status"><option value="">Tous</option>{statuses.map((s) => <option key={s} value={s}>{applicationStatusLabel(s)}</option>)}</select></label><label>Entretien<select name="interview_status"><option value="">Tous</option><option value="not_started">Non commencé</option><option value="in_progress">En cours</option><option value="completed">Terminé</option></select></label><label>Rendez-vous à partir du<input type="date" name="appointment_from" /></label><label>Rendez-vous jusqu’au<input type="date" name="appointment_until" /></label><button className="sc-button">Rechercher les dossiers</button></form>
    <LoadState loading={loading} error={error} retry={() => { setError(''); setLoading(true); setAttempt((n) => n + 1) }}><p>{total} candidat(s) accessible(s)</p><ul className="sc-management-list">{items.map((item) => <li className="sc-panel" key={item.id}><h2><Link to={`/staff/dossiers/${item.id}`}>{item.full_name}</Link></h2><p>Dossier n° {item.id} · {item.email}</p><p>Niveau : {item.current_level ?? 'Non renseigné'} · {item.application_count} candidature(s) accessible(s)</p><p>{item.latest_application_status ? `Dernière candidature n° ${item.latest_application_id} : ${applicationStatusLabel(item.latest_application_status)}` : 'Aucune candidature.'}</p><p>{item.next_appointment ? `Prochain rendez-vous : ${new Date(item.next_appointment).toLocaleString('fr-FR', { timeZone: 'Africa/Tunis' })} (heure de Tunis).` : 'Aucun rendez-vous futur accessible.'}</p><Link className="sc-button secondary" to={`/staff/dossiers/${item.id}`}>Ouvrir le dossier</Link></li>)}</ul>{!items.length && <p>Aucun dossier ne correspond aux filtres dans votre périmètre.</p>}<div className="sc-actions"><button className="sc-button secondary" disabled={!offset} onClick={() => { setOffset(offset - 20); setLoading(true) }}>Précédent</button><button className="sc-button secondary" disabled={offset + items.length >= total} onClick={() => { setOffset(offset + 20); setLoading(true) }}>Suivant</button></div></LoadState>
  </StaffShell>
}
