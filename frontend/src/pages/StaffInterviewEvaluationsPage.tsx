import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { StaffShell } from '../components/shared/StaffShell'
import { LoadState } from '../components/shared/LoadState'
import { useAuth } from '../components/shared/AuthContext'
import { interviewEvaluationApi, type EvaluationStatus, type StaffInterviewEvaluation } from '../services/api/interview-evaluations'

const statusLabel: Record<EvaluationStatus, string> = { pending: 'En attente', running: 'En cours', completed: 'Terminée', failed: 'Échec' }
const failureMessage = (error: unknown) => error instanceof Error ? error.message : 'Impossible de charger le rapport.'

function EvaluationReport({ report, applicationId, reload }: { report: StaffInterviewEvaluation; applicationId?: number; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  async function act(action: 'review' | 'retry' | 'regenerate') {
    setBusy(true); setError('')
    try {
      const result = action === 'review' ? await interviewEvaluationApi.review(report.evaluation_id, applicationId)
        : action === 'retry' ? await interviewEvaluationApi.retry(report.evaluation_id, applicationId)
          : await interviewEvaluationApi.regenerate(report.evaluation_id, applicationId)
      // Keep the displayed report current while the parent reload picks up the canonical state.
      void result
      reload()
    } catch (caught) { setError(failureMessage(caught)) } finally { setBusy(false) }
  }

  return <section className="sc-panel sc-staff-evaluation">
    <p className="sc-eyebrow">{report.institution_code} · Candidature n°{report.application_id}</p>
    <h2>{report.candidate_name}</h2>
    <p>Évaluation {statusLabel[report.status].toLowerCase()} · Génération {report.generation} · {report.model}</p>
    {error && <p role="alert" className="sc-error">{error}</p>}
    {report.status === 'pending' || report.status === 'running' ? <p role="status">Le rapport est traité par le service d’évaluation. Actualisez cette page pour vérifier son état.</p> : null}
    {report.status === 'failed' && <><p>Le rapport n’a pas pu être généré ({report.failure_code ?? 'erreur inconnue'}).</p><button className="sc-button" disabled={busy} onClick={() => act('retry')}>Relancer l’évaluation</button></>}
    {report.report && <>
      <p>{report.report.summary.level_summary}</p>
      <h3>Questions et critères</h3>
      <ol className="sc-evaluation-questions">{report.report.question_results.map((question) => <li key={question.turn_id}>
        <h4>{question.sequence}. {question.prompt}</h4>
        <p><strong>Réponse candidate :</strong> {question.candidate_answer?.type === 'free_text' ? question.candidate_answer.text : question.candidate_answer?.type === 'single_choice' ? question.candidate_answer.option_id : 'Aucune réponse enregistrée'}</p>
        <p><strong>Résultat :</strong> {question.earned_points === null ? 'Non évaluable' : `${question.earned_points} / ${question.max_points}`} · {question.feedback}</p>
        <ul>{question.criteria.map((criterion) => <li key={criterion.code}><strong>{criterion.competency_code} · {criterion.code}</strong> — {criterion.score === null ? 'Non évaluable' : `${criterion.score} / ${criterion.max_points}`} — {criterion.explanation}
          {criterion.evidence.map((evidence, index) => <blockquote key={index}>« {evidence.quote} »</blockquote>)}
        </li>)}</ul>
        {question.reference_answer && <details><summary>Référence interne</summary><p>{question.reference_answer}</p></details>}
        {question.correct_option_id && <p>Option correcte : {question.correct_option_id}</p>}
      </li>)}</ol>
      {([['Points forts', report.report.summary.strengths], ['Difficultés observées', report.report.summary.difficulties], ['Observations de motivation', report.report.summary.motivation_observations], ['Pistes de soutien', report.report.summary.support_suggestions]] as const).map(([title, findings]) => <section key={title}><h3>{title}</h3>{findings.length ? <ul>{findings.map((finding, index) => <li key={index}>{finding.text}{finding.evidence.map((evidence, quoteIndex) => <blockquote key={quoteIndex}>« {evidence.quote} »</blockquote>)}</li>)}</ul> : <p>Aucun élément suffisamment étayé.</p>}</section>)}
      <p>Revue humaine : {report.reviewed_at ? `effectuée le ${new Date(report.reviewed_at).toLocaleString('fr-FR')}` : 'en attente'}</p>
      {!report.reviewed_at && <button className="sc-button" disabled={busy} onClick={() => act('review')}>Marquer comme consulté</button>}
      <button className="sc-button secondary" disabled={busy} onClick={() => act('regenerate')}>Générer une nouvelle version</button>
    </>}
  </section>
}

function AdminQueue() {
  const [items, setItems] = useState<Awaited<ReturnType<typeof interviewEvaluationApi.adminList>>['data'] | null>(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [status, setStatus] = useState<EvaluationStatus | ''>('')
  useEffect(() => {
    const controller = new AbortController()
    interviewEvaluationApi.adminList(status || undefined, controller.signal).then(({ data }) => { if (!controller.signal.aborted) setItems(data) })
      .catch((caught: unknown) => { if (!controller.signal.aborted) setError(failureMessage(caught)) })
    return () => controller.abort()
  }, [refresh, status])
  return <>
    <label>État du rapport<select value={status} onChange={(event) => setStatus(event.target.value as EvaluationStatus | '')}>
      <option value="">Tous les états</option>{Object.entries(statusLabel).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
    </select></label>
    <LoadState loading={!items && !error} error={error} retry={() => { setError(''); setRefresh((value) => value + 1) }}>
      {items?.items.length === 0 && <p>Aucun rapport dans cette file.</p>}
      <ul className="sc-simple-list">{items?.items.map((item) => <li key={item.evaluation_id}>
        <div><strong>{item.candidate_name}</strong><p>{item.institution_code} · Candidature n°{item.application_id} · {statusLabel[item.status]}</p></div>
        <Link className="sc-button secondary" to={`/staff/interview-evaluations/${item.evaluation_id}`}>Ouvrir le rapport</Link>
      </li>)}</ul>
      {items && <button className="sc-button secondary" onClick={() => { setItems(null); setError(''); setRefresh((value) => value + 1) }}>Actualiser</button>}
    </LoadState>
  </>
}

function Detail({ evaluationId, applicationId, admin = false }: { evaluationId?: string; applicationId?: number; admin?: boolean }) {
  const [report, setReport] = useState<StaffInterviewEvaluation | null>(null)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  useEffect(() => {
    if (admin && applicationId !== undefined) return
    const controller = new AbortController()
    const request = applicationId !== undefined && !admin ? interviewEvaluationApi.forInterviewer(applicationId, controller.signal)
      : interviewEvaluationApi.adminDetail(evaluationId!, controller.signal)
    request.then(({ data }) => { if (!controller.signal.aborted) setReport(data) })
      .catch((caught: unknown) => { if (!controller.signal.aborted) setError(failureMessage(caught)) })
    return () => controller.abort()
  }, [admin, applicationId, evaluationId, refresh])
  async function requestEvaluation() {
    if (applicationId === undefined) return
    setError('')
    try { const { data } = await (admin ? interviewEvaluationApi.adminRequest(applicationId) : interviewEvaluationApi.request(applicationId)); setReport(data) }
    catch (caught) { setError(failureMessage(caught)) }
  }
  if (admin && applicationId !== undefined && !report) return <section className="sc-panel"><p>Demandez la génération du rapport pour cette candidature.</p>{error && <p role="alert" className="sc-error">{error}</p>}<button className="sc-button" onClick={requestEvaluation}>Demander l’évaluation</button></section>
  return <>
    {applicationId !== undefined && !admin && !report && <button className="sc-button" onClick={requestEvaluation}>Demander l’évaluation</button>}
    <LoadState loading={!report && !error} error={error} retry={() => { setError(''); setRefresh((value) => value + 1) }}>
      {report && <EvaluationReport report={report} applicationId={applicationId} reload={() => setRefresh((value) => value + 1)} />}
    </LoadState>
  </>
}

export default function StaffInterviewEvaluationsPage() {
  const { account } = useAuth()
  const { evaluationId, applicationId: applicationParam } = useParams()
  const id = applicationParam && /^[1-9]\d*$/.test(applicationParam) ? Number(applicationParam) : undefined
  return <StaffShell><h1>Évaluations d’entretien</h1>
    {account?.role === 'admin' && !evaluationId && !id ? <AdminQueue /> : evaluationId ? <Detail evaluationId={evaluationId} />
      : id ? <Detail applicationId={id} admin={account?.role === 'admin'} /> : <p role="alert" className="sc-error">Candidature ou rapport introuvable.</p>}
  </StaffShell>
}
