import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { apiClient } from '../../services/api/client'
import { managementError } from '../../services/api/management'
import { applicationStatusLabel } from '../../services/api/candidate'

type Activity = { candidate_id: number; applications: { id: number; program_code: string; program_name: string; institution: string; status: string; submitted_at: string | null; appointment: { id: number; starts_at: string; ends_at: string; confirmed_at: string } | null; interview_status: string | null; evaluation_status: string | null; report_url: string | null }[] }
export function CandidateActivity({ id }: { id: number }) {
  const [data, setData] = useState<Activity | null>(null); const [error, setError] = useState(''); const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true
    apiClient.getAuthenticated<Activity>(`/api/v1/staff/candidates/${id}/activity`).then(({ data }) => { if (active) { setData(data); setError('') } }).catch((e) => { if (active) setError(managementError(e)) })
    return () => { active = false }
  }, [id, attempt])
  return <section className="sc-panel"><h2>Candidatures, rendez-vous et entretiens</h2>{error ? <><p role="alert" className="sc-error">{error}</p><button className="sc-button secondary" onClick={() => setAttempt((n) => n + 1)}>Actualiser les démarches</button></> : data?.candidate_id === id ? <>{!data.applications.length && <p>Aucune démarche accessible.</p>}<ul className="sc-management-list">{data.applications.map((a) => <li key={a.id}><h3>{a.program_name} · {a.institution}</h3><p>Candidature n° {a.id} · {a.program_code} · {applicationStatusLabel(a.status)}</p>{a.submitted_at && <p>Transmise le {new Date(a.submitted_at).toLocaleString('fr-FR')}</p>}{a.appointment ? <p>Rendez-vous n° {a.appointment.id} : {new Date(a.appointment.starts_at).toLocaleString('fr-FR', { timeZone: 'Africa/Tunis' })} (heure de Tunis).</p> : <p>Aucun rendez-vous enregistré.</p>}<p>Entretien : {({ in_progress: 'En cours', completed: 'Terminé' } as Record<string, string>)[a.interview_status ?? ''] ?? 'Non commencé'}</p>{a.evaluation_status && <p>Rapport : {({ pending: 'En attente', running: 'En cours de génération', completed: 'Disponible', failed: 'Échec de génération' } as Record<string, string>)[a.evaluation_status] ?? 'État indisponible'}</p>}{a.report_url && <Link className="sc-button secondary" to={a.report_url}>Consulter le suivi du rapport</Link>}</li>)}</ul></> : <p role="status">Chargement des démarches…</p>}</section>
}
