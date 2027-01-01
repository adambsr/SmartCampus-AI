import { useEffect, useState } from 'react'
import { documentsApi, indexLabel, managementError, type IndexJob } from '../../services/api/management'

const changes: Record<string, string> = { created: 'Création', updated: 'Modification', new_version: 'Nouvelle version', published: 'Publication', withdrawn: 'Retrait', archived: 'Archivage', deleted: 'Suppression' }
export function DocumentIndexing({ id, refresh }: { id: string; refresh: string }) {
  const [jobs, setJobs] = useState<IndexJob[]>([]); const [passages, setPassages] = useState<number | null>(null)
  const [history, setHistory] = useState<{ id: number; change_type: string; document_version: number; changed_at: string }[]>([])
  const [error, setError] = useState(''); const [notice, setNotice] = useState(''); const [busy, setBusy] = useState(false); const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let active = true; let timer: ReturnType<typeof setTimeout>
    async function load() {
      try { const { data } = await documentsApi.jobs(id); if (!active) return; setJobs(data.items); setPassages(data.indexed_passages); setError(''); if (data.items.some((j) => ['pending', 'running'].includes(j.status))) timer = setTimeout(load, 5000) }
      catch (e) { if (active) setError(managementError(e)) }
    }
    void load()
    documentsApi.changes(id).then(({ data }) => { if (active) setHistory(data.items) }).catch((e) => { if (active) setError(managementError(e)) })
    return () => { active = false; clearTimeout(timer) }
  }, [id, refresh, attempt])
  async function retry() {
    setBusy(true); setNotice('')
    try { const { data } = await documentsApi.retry(id); setNotice(`${data.retried_job_ids.length} traitement(s) remis en attente.`); setAttempt((n) => n + 1) }
    catch (e) { setError(managementError(e)) } finally { setBusy(false) }
  }
  return <><section className="sc-panel"><div className="sc-title-row"><h2>Traitement vectoriel</h2><button className="sc-button secondary" onClick={() => setAttempt((n) => n + 1)}>Actualiser le suivi</button></div><p>{passages === null ? 'Chargement du nombre de passages…' : `${passages} passage(s) actuellement stocké(s).`}</p><p>Un passage stocké reste soumis à la publication, à la version courante et à la politique des sources.</p>{error && <p role="alert" className="sc-error">{error}</p>}{notice && <p role="status">{notice}</p>}{jobs.some((job) => job.status === 'failed') && <button className="sc-button" disabled={busy} onClick={retry}>{busy ? 'Relance…' : 'Relancer les traitements échoués'}</button>}<ul className="sc-management-list">{jobs.map((job) => <li key={job.id}><strong>Traitement n° {job.id} · {indexLabel(job)}</strong><p>{job.action === 'remove' ? 'Retrait des passages' : 'Indexation'} · {job.attempts} tentative(s) · créé le {new Date(job.created_at).toLocaleString('fr-FR')}</p>{job.finished_at && <p>Terminé le {new Date(job.finished_at).toLocaleString('fr-FR')}</p>}{job.error_code && <p className="sc-error">Code : {job.error_code}. {['EMBEDDING_UNAVAILABLE', 'EMBEDDING_TIMEOUT'].includes(job.error_code) ? 'Service d’embeddings indisponible. Réessayez après rétablissement.' : 'Vérifiez le fichier et le service de traitement avant de relancer.'}</p>}</li>)}</ul>{!jobs.length && passages !== null && <p>Aucun traitement enregistré.</p>}</section><section className="sc-panel"><h2>Historique des mises à jour</h2><ul>{history.map((item) => <li key={item.id}>{changes[item.change_type] ?? 'Changement'} · version {item.document_version} · {new Date(item.changed_at).toLocaleString('fr-FR')}</li>)}</ul>{!history.length && <p>Aucune mise à jour disponible.</p>}</section></>
}
