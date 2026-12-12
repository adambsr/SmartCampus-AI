import { useEffect, useState, type FormEvent } from 'react'
import { Link, useParams } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { LoadState } from '../components/shared/LoadState'
import { EquivalenceReportView } from '../components/shared/EquivalenceReportView'
import { reviewLabels } from '../components/shared/equivalence-report-labels'
import { ApiError } from '../services/api/api-error'
import { equivalenceReviewApi, type AdminReportDetail, type FinalOutcome, type ReviewStatus } from '../services/api/equivalence'

const base = '/staff/equivalences'
const pageSize = 20
const errorMessage = (error: unknown) => error instanceof Error ? error.message : 'Impossible de charger les rapports.'

function ReviewQueue() {
  const [status, setStatus] = useState<ReviewStatus>('pending_review')
  const [includeStale, setIncludeStale] = useState(false)
  const [page, setPage] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [result, setResult] = useState<Awaited<ReturnType<typeof equivalenceReviewApi.list>>['data'] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    equivalenceReviewApi.list(status, includeStale, pageSize, page * pageSize, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setResult(data) })
      .catch((error: unknown) => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [status, includeStale, page, refresh])

  function loadPage(nextPage: number) {
    setError('')
    setResult(null)
    setPage(nextPage)
    setRefresh((value) => value + 1)
  }

  return <section className="sc-panel">
    <div className="sc-equivalence-fields">
      <label>État de la revue
        <select value={status} onChange={(event) => { setStatus(event.target.value as ReviewStatus); loadPage(0) }}>
          {Object.entries(reviewLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
      </label>
      <label className="sc-check">
        <input type="checkbox" checked={includeStale} onChange={(event) => { setIncludeStale(event.target.checked); loadPage(0) }} />
        Inclure les rapports historiques
      </label>
    </div>
    <LoadState error={error} loading={!result && !error} retry={() => loadPage(page)}>
      {result?.items.length === 0 && <p>Aucun rapport pour cette sélection.</p>}
      {!!result?.items.length && <ul className="sc-equivalence-list">{result.items.map((report) =>
        <li key={report.id} className="sc-equivalence-item">
          <strong>{report.candidate_name}</strong>
          <p className="sc-hint">{report.target_program_code} · Année {report.target_year}
            {report.target_track && ' · ' + report.target_track} · Dossier n°{report.request_id}, v{report.request_version}
            {report.stale_reason && ' · Rapport historique'}</p>
          <Link className="sc-button secondary" to={base + '/' + report.id}>Ouvrir le rapport n°{report.id}</Link>
        </li>)}</ul>}
      {!!result && result.total > pageSize && <div className="sc-actions">
        <button type="button" className="sc-button secondary" disabled={page === 0} onClick={() => loadPage(page - 1)}>Page précédente</button>
        <button type="button" className="sc-button secondary" disabled={(page + 1) * pageSize >= result.total} onClick={() => loadPage(page + 1)}>Page suivante</button>
      </div>}
    </LoadState>
  </section>
}

function ReviewDetail({ id }: { id: number }) {
  const [report, setReport] = useState<AdminReportDetail | null>(null)
  const [error, setError] = useState('')
  const [decisionError, setDecisionError] = useState('')
  const [notice, setNotice] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [outcome, setOutcome] = useState<FinalOutcome>('approved')
  const [justification, setJustification] = useState('')
  const [confirming, setConfirming] = useState(false)
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    equivalenceReviewApi.detail(id, controller.signal)
      .then(({ data }) => { if (!controller.signal.aborted) setReport(data) })
      .catch((error: unknown) => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [id, refresh])

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!confirming) {
      setConfirming(true)
      return
    }
    setSaving(true)
    setDecisionError('')
    try {
      const { data } = await equivalenceReviewApi.decide(id, outcome, justification)
      setReport(data)
      setNotice('Décision enregistrée.')
    } catch (error) {
      setDecisionError(errorMessage(error))
      if (error instanceof ApiError && error.status === 409) {
        setConfirming(false)
        setReport(null)
        setRefresh((value) => value + 1)
      }
    } finally {
      setSaving(false)
    }
  }

  return <>
    <Link className="sc-back" to={base}>← File de revue</Link>
    {notice && <p role="status" className="sc-success">{notice}</p>}
    {decisionError && <p role="alert" className="sc-error">{decisionError}</p>}
    <LoadState loading={!report && !error} error={error} retry={() => { setError(''); setRefresh((value) => value + 1) }}>
      {report && <>
        <p className="sc-hint">{report.candidate_name} · Dossier n°{report.request_id}</p>
        <EquivalenceReportView report={report} reviewerId={report.decision?.reviewer_id} />
        {report.review_status === 'pending_review' && !report.stale_reason && <section className="sc-panel">
          <h2>Rendre une décision</h2>
          <form className="sc-form" onSubmit={save}>
            <label><span id="equivalence-decision-label">Décision</span>
              <select aria-labelledby="equivalence-decision-label" value={outcome} disabled={confirming}
                onChange={(event) => setOutcome(event.target.value as FinalOutcome)}>
                <option value="approved">Valider</option><option value="rejected">Refuser</option>
              </select>
            </label>
            <label>Justification communiquée au candidat
              <textarea value={justification} required maxLength={2000} rows={5} readOnly={confirming}
                onChange={(event) => setJustification(event.target.value)} />
            </label>
            {confirming && <p role="status">Confirmez l’enregistrement définitif de cette décision pour le rapport n°{id}.</p>}
            <div className="sc-actions">
              <button className="sc-button" disabled={saving || !justification.trim()}>
                {confirming ? 'Confirmer la décision' : 'Vérifier la décision'}
              </button>
              {confirming && <button type="button" className="sc-button secondary" disabled={saving}
                onClick={() => setConfirming(false)}>Modifier</button>}
            </div>
          </form>
        </section>}
      </>}
    </LoadState>
  </>
}

export default function AdminEquivalenceReportsPage() {
  const { reportId } = useParams()
  const id = reportId && /^[1-9]\d*$/.test(reportId) && Number.isSafeInteger(Number(reportId)) ? Number(reportId) : null
  return <StaffShell>
    <h1>Revue des équivalences</h1>
    <div className="sc-equivalence-page">
      {id ? <ReviewDetail key={id} id={id} /> : reportId ? <Link to={base}>Rapport introuvable. Retour à la file de revue</Link> : <ReviewQueue />}
    </div>
  </StaffShell>
}
